"""Skip when usage is over (T-187, SPEC §8.4.2), wired (core.template_schedule).

Pinned:

* the switch is ``schedule.usage_skip`` (a percent; ``true`` = 80), stored
  only when on: a 0.24 schedule keeps its exact shape, and turning it on or
  off never re-arms the schedule;
* on, with the account the run would use at its limit (cooling after a
  limit, a session on it held at its limit, or a fresh reading at or past
  the percent), a due run does not start: the history says why and when
  (``skipped`` + ``reason: skipped_usage``), the row's ``last_skip`` says it,
  the slot is spent (the next run stays as it was), and it is NOT a failure:
  no unattended item (Needs you), no ``template.run_skipped`` (the bell);
* off, or with usage that can't be read, the same run starts;
* Run now never skips;
* a route with a schedule skips the same way (``flight.changed``, no flight).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.providers import auth_profiles as ap
from backend.providers import profile_home as ph
from backend.web import server
from backend.web.core import flights as F
from backend.web.core import limit_holds
from backend.web.core import session_create as sc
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
    # A skip over usage is never a Needs you item: any report fails the test.
    from backend.web.core import unattended

    alerts: list = []
    for fn in ("report_template_failure", "report_plan_failure"):
        monkeypatch.setattr(
            unattended, fn, lambda *a, _fn=fn, **k: alerts.append(_fn) or None
        )
    # The account readers: one pool-less Claude Code account, usage unknown.
    usage = {"pct": None, "cooling": None, "reads": 0}

    def fresh(_ph, agent, pid, now):
        usage["reads"] += 1
        return usage["pct"]

    monkeypatch.setattr(sc, "_fresh_pct", fresh)
    monkeypatch.setattr(sc, "next_with_room", lambda program, **k: None)
    monkeypatch.setattr(
        ph, "cooling_until", lambda agent, pid, now=None: usage["cooling"]
    )
    monkeypatch.setattr(ap, "effective_profile_id", lambda pid: pid or "")
    monkeypatch.setattr(ap, "pool", lambda agent: None)
    monkeypatch.setattr(ts, "_default_program", lambda: "claude")
    limit_holds._reset_for_tests()
    yield {
        "made": made,
        "events": events,
        "alerts": alerts,
        "usage": usage,
        "tmp": tmp_path,
    }
    limit_holds._reset_for_tests()
    monkeypatch.undo()
    time.tzset()


def at(day: int, h: int, mi: int = 0, s: int = 0) -> float:
    return time.mktime(dt.datetime(2026, 10, day, h, mi, s).timetuple())


def _tpl(repo, **sched):
    return {
        "name": "nightly",
        "program": "claude",
        "repo_path": str(repo),
        "prompt": "do the thing",
        "schedule": {"at": "03:00", "days": "daily", **sched},
    }


def _tick(now):
    return asyncio.run(ts.tick(now=now, here=True))


# --------------------------------------------------------------------------- #
# shape
# --------------------------------------------------------------------------- #
def test_a_024_schedule_keeps_its_exact_shape():
    raw = {"at": "03:00", "days": "daily"}
    assert ts.normalize_schedule(raw) == raw
    assert ts.normalize_schedule({**raw, "usage_skip": False}) == raw
    assert ts.normalize_schedule({**raw, "usage_skip": 0}) == raw


def test_the_switch_is_a_percent_and_true_is_80():
    raw = {"at": "03:00", "days": "daily"}
    assert ts.normalize_schedule({**raw, "usage_skip": True})["usage_skip"] == 80
    assert ts.normalize_schedule({**raw, "usage_skip": 95})["usage_skip"] == 95
    assert (
        ts.normalize_schedule({"cron": "0 3 * * *", "usage_skip": 50})["usage_skip"]
        == 50
    )
    for bad in (101, -5, "lots"):
        with pytest.raises(ValueError):
            ts.normalize_schedule({**raw, "usage_skip": bad})


def test_turning_it_on_never_rearms_the_schedule():
    raw = {"at": "03:00", "days": "daily"}
    on = ts.normalize_schedule({**raw, "usage_skip": 80})
    assert ts.signature(on) == ts.signature(ts.normalize_schedule(raw))


def test_the_templates_route_stores_it_only_when_on(_isolated):
    body = _tpl(_isolated["tmp"], usage_skip=80)
    r = client.post("/api/templates", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["template"]["schedule"]["usage_skip"] == 80
    r = client.post("/api/templates", json=_tpl(_isolated["tmp"]))
    assert "usage_skip" not in r.json()["template"]["schedule"]


# --------------------------------------------------------------------------- #
# the check
# --------------------------------------------------------------------------- #
def test_unknown_usage_never_skips(_isolated):
    assert ts.usage_over("claude", 80, now=at(13, 3)) == ""
    assert _isolated["usage"]["reads"] == 1


def test_a_cooling_account_is_at_its_limit(_isolated):
    _isolated["usage"]["cooling"] = at(13, 5)
    assert ts.usage_over("claude", 80, now=at(13, 3)) == "Claude Code is at its limit"


def test_a_fresh_reading_past_the_percent_is_over(_isolated):
    _isolated["usage"]["pct"] = 85.4
    assert (
        ts.usage_over("claude", 80, now=at(13, 3))
        == "Claude Code is at 85% of its 5-hour window"
    )
    assert ts.usage_over("claude", 90, now=at(13, 3)) == ""
    _isolated["usage"]["pct"] = 100.0
    assert ts.usage_over("claude", 90, now=at(13, 3)) == "Claude Code is at its limit"


def test_the_account_is_the_one_the_pool_would_pick(_isolated, monkeypatch):
    """A pool's start moves to the next account with room: that one is read
    (by its label), not the default."""
    seen: list = []
    monkeypatch.setattr(
        sc,
        "next_with_room",
        lambda program, **k: seen.append(k)
        or {"profile_id": "work", "label": "Work", "from": "Home", "why": "limit"},
    )
    monkeypatch.setattr(ap, "pool", lambda agent: {"labels": {"work": "Work"}})
    reads: list = []

    def fresh(_ph, agent, pid, now):
        reads.append(pid)
        return 99.0

    monkeypatch.setattr(sc, "_fresh_pct", fresh)
    assert ts.usage_over("claude", 80, now=at(13, 3)) == (
        "Work is at 99% of its 5-hour window"
    )
    assert reads == ["work"]
    assert seen == [{"automatic": True, "now": at(13, 3)}]


def test_a_session_held_at_its_limit_on_the_same_account(_isolated, monkeypatch):
    """The queue's holds (core.limit_holds, read only) say the limit is
    known: a session on the same agent and account held until later."""
    monkeypatch.setattr(
        server.ENGINE,
        "instances",
        {
            "other": SimpleNamespace(Program="codex", ProfileId=""),
            "busy": SimpleNamespace(Program="claude --x", ProfileId=""),
        },
    )
    dict.__setitem__(limit_holds.HOLDS, "other", at(13, 5))
    assert ts.usage_over("claude", 80, now=at(13, 3)) == ""
    dict.__setitem__(limit_holds.HOLDS, "busy", at(13, 2))  # already over
    assert ts.usage_over("claude", 80, now=at(13, 3)) == ""
    dict.__setitem__(limit_holds.HOLDS, "busy", at(13, 5))
    assert ts.usage_over("claude", 80, now=at(13, 3)) == "Claude Code is at its limit"


def test_a_reader_that_blows_up_never_skips(_isolated, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(ph, "cooling_until", boom)
    assert ts.usage_over("claude", 80, now=at(13, 3)) == ""


# --------------------------------------------------------------------------- #
# the tick
# --------------------------------------------------------------------------- #
def test_on_and_at_its_limit_the_due_run_is_skipped_quietly(_isolated):
    from backend.web.addons import templates

    templates.save_template(_tpl(_isolated["tmp"], usage_skip=80))
    _tick(at(12, 12))  # arm
    _isolated["usage"]["cooling"] = at(13, 6)
    assert _tick(at(13, 3, 0, 20)) == []
    assert _isolated["made"] == []
    rec = ts.load_runs()["nightly"]
    (entry,) = rec["history"]
    assert entry["reason"] == ts.SKIPPED_USAGE
    assert entry["skipped"] == "Claude Code is at its limit"
    assert entry["at"] == at(13, 3, 0, 20)
    assert rec["last_skip"] == entry["skipped"]
    # Not a failure: no Needs you item, no bell event, no error.
    assert _isolated["alerts"] == []
    assert [e for e, _ in _isolated["events"]] == ["template.usage_skipped"]
    assert not rec.get("last_error")
    row = ts.status_for(templates.list_templates(), now=at(13, 3, 5))["runs"]["nightly"]
    assert row["last_skip"] == "Claude Code is at its limit"
    assert row["last_skip_at"] == at(13, 3, 0, 20)
    assert row["health"]["state"] == "skipped"
    assert row["health"]["missed"] == 0
    assert not row["last_error"]
    # The next run stays as it was: tomorrow 03:00.
    assert row["next_at"] == at(14, 3)
    # Same slot: never re-tried, even once the account has room.
    _isolated["usage"]["cooling"] = None
    assert _tick(at(13, 3, 2)) == []
    # The next slot, with room, starts.
    assert _tick(at(14, 3, 0, 20)) == ["nightly"]


def test_switch_off_the_same_run_starts(_isolated):
    from backend.web.addons import templates

    templates.save_template(_tpl(_isolated["tmp"]))
    _tick(at(12, 12))
    _isolated["usage"]["cooling"] = at(13, 6)
    _isolated["usage"]["pct"] = 100.0
    assert _tick(at(13, 3, 0, 20)) == ["nightly"]
    assert len(_isolated["made"]) == 1
    # Off reads no usage at all: today's behaviour exactly.
    assert _isolated["usage"]["reads"] == 0


def test_switch_on_with_unknown_usage_the_run_starts(_isolated):
    from backend.web.addons import templates

    templates.save_template(_tpl(_isolated["tmp"], usage_skip=80))
    _tick(at(12, 12))
    assert _tick(at(13, 3, 0, 20)) == ["nightly"]
    assert len(_isolated["made"]) == 1
    assert _isolated["usage"]["reads"] == 1


def test_run_now_never_skips(_isolated):
    from backend.web.addons import templates

    templates.save_template(_tpl(_isolated["tmp"], usage_skip=80))
    _isolated["usage"]["cooling"] = at(13, 6)
    r = client.post("/api/templates/nightly/run")
    assert r.status_code in (200, 202), r.text
    assert len(_isolated["made"]) == 1


def test_a_scheduled_route_skips_the_same_way(_isolated):
    repo = _isolated["tmp"]
    p = F.save_plan(
        {
            "name": "Nightly",
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "09:00", "days": "daily", "usage_skip": 80},
            },
            "session": {"repo_path": str(repo), "program": "claude"},
            "steps": [{"kind": "agent", "config": {"prompt": "Tidy"}}],
        }
    )
    assert p["trigger"]["schedule"]["usage_skip"] == 80
    calls: list = []

    async def start(body):
        calls.append(body)
        return {"id": "f_x", "session": "s"}

    asyncio.run(ts.tick_flights(now=at(29, 8), here=True, start=start))
    _isolated["usage"]["pct"] = 92.0
    assert asyncio.run(ts.tick_flights(now=at(29, 9, 1), here=True, start=start)) == []
    assert calls == []
    rec = ts.load_runs(ts.flight_runs_path())[p["id"]]
    assert rec["history"][0]["reason"] == ts.SKIPPED_USAGE
    assert rec["last_skip"] == "Claude Code is at 92% of its 5-hour window"
    assert _isolated["alerts"] == []
    assert [e for e, _ in _isolated["events"]] == ["flight.changed"]
    # Next day with room it takes off.
    _isolated["usage"]["pct"] = 10.0
    assert asyncio.run(ts.tick_flights(now=at(30, 9, 1), here=True, start=start)) == [
        p["id"]
    ]


def test_a_route_with_the_switch_off_takes_off(_isolated):
    p = F.save_plan(
        {
            "name": "Nightly",
            "trigger": {"kind": "schedule", "schedule": {"at": "09:00"}},
            "session": {"repo_path": str(_isolated["tmp"])},
            "steps": [{"kind": "agent", "config": {"prompt": "Tidy"}}],
        }
    )
    assert "usage_skip" not in p["trigger"]["schedule"]
    calls: list = []

    async def start(body):
        calls.append(body)
        return {"id": "f_x", "session": "s"}

    _isolated["usage"]["cooling"] = at(29, 12)
    asyncio.run(ts.tick_flights(now=at(29, 8), here=True, start=start))
    assert asyncio.run(ts.tick_flights(now=at(29, 9, 1), here=True, start=start)) == [
        p["id"]
    ]
    assert _isolated["usage"]["reads"] == 0
