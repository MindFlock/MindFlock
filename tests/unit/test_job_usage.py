"""Scheduled job usage (core.job_usage, routes/job_usage).

The math is pure and runs on injected inputs: the meter's move per window
(with a reset mid-run), the job's share of the fleet's work when other
sessions ran at the same time, the close rules, runs per week from a
schedule, the averages. The tracker's tick runs on injected sessions,
activities, flights, tokens and meter — never the real engine, never the
real usage API (``claude_usage_api._fetch_raw`` is stubbed to fail loudly).
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import job_usage as ju
from backend.web.core import template_schedule as ts

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def no_network(monkeypatch, tmp_path):
    from backend.providers import claude_usage_api as api

    def boom():
        raise AssertionError("the real usage API was called")

    monkeypatch.setattr(api, "_fetch_raw", boom)
    # The cache-only read at run start: nothing cached.
    monkeypatch.setattr(ju, "_cached_meter", lambda: None)
    monkeypatch.setenv("MINDFLOCK_JOB_USAGE_FILE", str(tmp_path / "ju.json"))


def meter(session, weekly, s_end=10_000.0, w_end=500_000.0, at=0.0):
    return {
        "at": at,
        "session": session,
        "session_end": s_end,
        "weekly": weekly,
        "weekly_end": w_end,
    }


class Inst:
    def __init__(self, title, program="claude"):
        self.Title = title
        self.Program = program


# --------------------------------------------------------------------------- #
# Pure math
# --------------------------------------------------------------------------- #
def test_meter_reading_normalizes_the_live_shape():
    live = {
        "session": {"percent_used": 12.5, "end": 100.0},
        "weekly": {"percent_used": 40, "end": 900.0},
        "fetched_at": 50.0,
    }
    assert ju.meter_reading(live) == {
        "at": 50.0,
        "session": 12.5,
        "session_end": 100.0,
        "weekly": 40.0,
        "weekly_end": 900.0,
    }
    weekly_only = ju.meter_reading(
        {"session": None, "weekly": {"percent_used": 3}}, 7.0
    )
    assert weekly_only["session"] is None and weekly_only["weekly"] == 3.0
    assert ju.meter_reading(None) is None
    assert ju.meter_reading({"session": None, "weekly": None}) is None


def test_window_part_plain_move():
    assert ju.window_part(10.0, 1000.0, 13.5, 1000.0) == (3.5, False)
    assert ju.window_part(10.0, 1000.0, 10.0, 1000.0) == (0.0, False)


def test_window_part_reset_mid_run_takes_the_after_value():
    # The percent went down: the window rolled over.
    assert ju.window_part(90.0, 1000.0, 4.0, 1000.0) == (4.0, True)
    # The end moved forward by hours, even though the percent rose.
    assert ju.window_part(2.0, 1000.0, 6.0, 1000.0 + 5 * 3600) == (6.0, True)
    # A small wobble in the end is not a reset.
    assert ju.window_part(2.0, 1000.0, 6.0, 1060.0) == (4.0, False)


def test_window_part_missing_meter():
    assert ju.window_part(None, None, 5.0, 1.0) == (None, False)
    assert ju.window_part(5.0, 1.0, None, None) == (None, False)


def test_fleet_delta_counts_new_sessions_from_zero():
    before = {"a": {"cost": 1.0, "tokens": 100}, "gone": {"cost": 5.0, "tokens": 9}}
    after = {"a": {"cost": 1.5, "tokens": 150}, "new": {"cost": 2.0, "tokens": 50}}
    assert ju.fleet_delta(before, after) == {"cost": 2.5, "tokens": 100.0}
    assert ju.fleet_delta(None, after) is None


def test_job_share_by_cost_then_tokens():
    assert ju.job_share((1.0, 10), {"cost": 4.0, "tokens": 999}) == 0.25
    # No cost on either side: tokens decide.
    assert ju.job_share((0.0, 30), {"cost": 0.0, "tokens": 120}) == 0.25
    # The fleet total lost a closed session: never more than all of it.
    assert ju.job_share((3.0, 10), {"cost": 2.0, "tokens": 5}) == 1.0
    # Zero work on both sides: nothing to divide by.
    assert ju.job_share((0.0, 0), {"cost": 0.0, "tokens": 0}) is None
    # The job did nothing while the fleet worked: its share is 0.
    assert ju.job_share((0.0, 0), {"cost": 1.0, "tokens": 50}) == 0.0
    assert ju.job_share((1.0, 1), None) is None


def test_attribute_overlap():
    # Fleet known: the others' part is taken out.
    assert ju.attribute(8.0, 0.25, True) == (2.0, False)
    # Fleet unknown and others were busy: the raw move, flagged.
    assert ju.attribute(8.0, None, True) == (8.0, True)
    assert ju.attribute(8.0, None, False) == (8.0, False)
    assert ju.attribute(None, 0.5, True) == (None, False)


def test_measure_attributes_overlap_and_flags_reset():
    run = {
        "id": "r1",
        "started_at": 1000.0,
        "trigger": "schedule",
        "sessions": ["job-1"],
        "meter_before": meter(80.0, 20.0, s_end=2000.0),
        "fleet_before": {"other": {"cost": 1.0, "tokens": 100}},
        "tokens": {
            "job-1": {
                "in": 10,
                "out": 20,
                "cache_read": 60,
                "cache_write": 10,
                "cost": 1.0,
            }
        },
        "shared": True,
    }
    after = meter(6.0, 24.0, s_end=2000.0 + 5 * 3600)  # the 5-hour window reset
    fleet_after = {
        "other": {"cost": 4.0, "tokens": 400},
        "job-1": {"cost": 1.0, "tokens": 100},
    }
    rec = ju.measure(run, 1600.0, after, fleet_after, True)
    assert rec["duration_s"] == 600.0
    assert rec["tokens"]["total"] == 100 and rec["cost"] == 1.0
    assert rec["share"] == 0.25  # 1.0 of the fleet's 4.0 over the run
    assert rec["session_reset"] is True and rec["session_raw_pct"] == 6.0
    assert rec["session_pct"] == 1.5
    assert rec["weekly_pct"] == 1.0  # 4 points × 0.25
    assert rec["shared"] is False and rec["others_busy"] is True


def test_measure_without_fleet_is_raw_and_shared():
    run = {
        "started_at": 0.0,
        "meter_before": meter(10.0, 5.0),
        "tokens": {},
        "shared": True,
    }
    rec = ju.measure(run, 60.0, meter(13.0, 5.5), None, True)
    assert rec["session_pct"] == 3.0 and rec["weekly_pct"] == 0.5
    assert rec["shared"] is True


def test_measure_missing_meter_and_other_agents():
    run = {
        "started_at": 0.0,
        "meter_before": None,
        "tokens": {"x": {"in": 5, "out": 5}},
    }
    rec = ju.measure(run, 30.0, meter(1.0, 1.0), {}, True)
    assert rec["session_pct"] is None and rec["weekly_pct"] is None
    codex = ju.measure(run, 30.0, meter(1.0, 1.0), {}, False)
    assert codex["metered"] is False and codex["weekly_pct"] is None
    assert codex["tokens"]["total"] == 10 and codex["duration_s"] == 30.0


# --------------------------------------------------------------------------- #
# When a run is over
# --------------------------------------------------------------------------- #
def _obs(activity="idle", exists=True, ended=0.0, title="s"):
    return {
        "sessions": {
            title: {"exists": exists, "activity": activity, "turn_ended_at": ended}
        }
    }


def test_close_waits_while_busy_then_settles():
    run = {"started_at": 0.0, "sessions": ["s"]}
    how, _, upd = ju.close_decision(run, _obs("working"), 30.0)
    assert how is None and upd["seen_busy"] == {"s": True}
    run.update(upd)
    how, _, upd = ju.close_decision(run, _obs("idle"), 300.0)
    assert how is None and upd["idle_since"] == 300.0
    run.update(upd)
    how, _, _ = ju.close_decision(run, _obs("idle"), 300.0 + ju.SETTLE_S - 1)
    assert how is None
    how, ended, _ = ju.close_decision(run, _obs("idle"), 300.0 + ju.SETTLE_S)
    assert how == "finished" and ended == 300.0  # ended when it went quiet


def test_an_unread_session_is_neither_usage_nor_finished():
    """A row listed before its agent was read says "starting"
    (server.UNREAD_ACTIVITY): it is not work to count, and a run that saw
    its session busy does not close on it either."""
    run = {"started_at": 0.0, "sessions": ["s"]}
    how, _, upd = ju.close_decision(run, _obs("starting"), 30.0)
    assert how is None and not (upd.get("seen_busy") or {}).get("s")
    run.update(upd)
    how, _, upd = ju.close_decision(run, _obs("working"), 60.0)
    run.update(upd)
    for t in (300.0, 300.0 + ju.SETTLE_S, 300.0 + 10 * ju.SETTLE_S):
        how, _, upd = ju.close_decision(run, _obs("starting"), t)
        assert how is None, t
        run.update(upd)


def test_close_busy_again_resets_the_settle():
    run = {
        "started_at": 0.0,
        "sessions": ["s"],
        "seen_busy": {"s": True},
        "idle_since": 100.0,
    }
    how, _, upd = ju.close_decision(run, _obs("working"), 150.0)
    assert how is None and upd["idle_since"] is None


def test_close_turn_ended_counts_as_worked():
    # A fast run whose busy spell fell between two ticks: the turn_ended
    # signal says it worked.
    run = {"started_at": 10.0, "sessions": ["s"], "idle_since": 20.0}
    how, _, _ = ju.close_decision(run, _obs("idle", ended=15.0), 20.0 + ju.SETTLE_S)
    assert how == "finished"
    # A turn that ended BEFORE the run started proves nothing.
    run = {"started_at": 10.0, "sessions": ["s"], "idle_since": 20.0}
    how, _, _ = ju.close_decision(run, _obs("idle", ended=5.0), 20.0 + ju.SETTLE_S)
    assert how is None


def test_close_not_yet_started_session_waits():
    # Right after the create the snapshot may not list it ("offline").
    run = {"started_at": 0.0, "sessions": ["s"]}
    how, _, upd = ju.close_decision(run, _obs("offline"), 30.0)
    assert how is None and "idle_since" not in upd


def test_close_gone_session_and_timeout():
    run = {"started_at": 0.0, "sessions": ["s"]}
    assert ju.close_decision(run, _obs(exists=False), 50.0)[0] == "closed"
    assert ju.close_decision(run, _obs("working"), ju.MAX_OPEN_S)[0] == "timed_out"


def test_close_route_follows_its_flight():
    run = {
        "started_at": 0.0,
        "sessions": ["s"],
        "flight": "f1",
        "seen_busy": {"s": True},
    }
    flying = dict(_obs("idle"), flight={"state": "running"})
    how, _, upd = ju.close_decision(run, flying, 500.0)
    assert how is None and "idle_since" not in upd  # idle between stops
    landed = dict(_obs("idle"), flight={"state": "done"})
    assert ju.close_decision(run, landed, 500.0)[0] == "flight_done"
    gone = dict(_obs("idle"), flight={"state": "", "gone": True})
    assert ju.close_decision(run, gone, 500.0)[0] == "flight_gone"


# --------------------------------------------------------------------------- #
# Runs per week and averages
# --------------------------------------------------------------------------- #
def test_runs_per_week():
    assert ju.runs_per_week({"at": "21:00", "days": "daily"}) == 7.0
    assert ju.runs_per_week({"at": "21:00", "days": "weekdays"}) == 5.0
    assert ju.runs_per_week({"cron": "*/30 * * * *"}) == 336.0
    assert ju.runs_per_week({"cron": "0 9 * * 1-5"}) == 5.0
    assert ju.runs_per_week({"cron": "0 9,17 * * *"}) == 14.0
    now = _dt.datetime(2026, 12, 21, 12).timestamp()
    monthly = ju.runs_per_week({"cron": "0 9 1 * *"}, now)
    assert 0 < monthly < 1
    assert ju.runs_per_week({"at": "21:00", "days": "daily", "paused": True}) == 0.0
    assert ju.runs_per_week({"once": "2026-12-25T09:00"}) is None
    assert ju.runs_per_week(None) is None


def test_summarize():
    runs = [
        {
            "duration_s": 600,
            "tokens": {"total": 1000},
            "cost": 1.0,
            "session_pct": 3.0,
            "weekly_pct": 0.5,
        },
        {
            "duration_s": 900,
            "tokens": {"total": 3000},
            "cost": 2.0,
            "session_pct": 5.0,
            "weekly_pct": 0.7,
            "shared": True,
        },
        {
            "duration_s": 60,
            "tokens": {"total": 2000},
            "cost": 0.0,
            "session_pct": None,
            "weekly_pct": None,
        },
    ]
    s = ju.summarize(runs, per_week=7.0)
    assert s["runs"] == 3
    assert s["median_duration_s"] == 600
    assert s["avg_duration_s"] == 520.0
    assert s["avg_tokens"] == 2000
    assert s["avg_session_pct"] == 4.0
    assert s["avg_weekly_pct"] == 0.6
    assert s["week_share_pct"] == 4.2
    assert s["shared_runs"] == 1 and s["last"] is runs[0]
    empty = ju.summarize([], per_week=5.0)
    assert empty["runs"] == 0 and empty["avg_duration_s"] is None
    assert empty["week_share_pct"] is None


# --------------------------------------------------------------------------- #
# The tracker, end to end on injected readings
# --------------------------------------------------------------------------- #
def _tick(now, insts, acts, fleet_tokens, meter_now, flight=None, ended=None):
    return ju.tick(
        now,
        instances=insts,
        activities=acts,
        turn_ended=lambda t: (ended or {}).get(t, 0.0),
        flight_of=lambda fid: flight,
        live_meter=lambda: meter_now,
        tokens_of=lambda inst: fleet_tokens.get(inst.Title, {}),
        is_claude=lambda inst: inst.Program == "claude",
    )


def test_run_opens_tracks_and_closes_with_attribution():
    live0 = {
        "session": {"percent_used": 10.0, "end": 9e9},
        "weekly": {"percent_used": 30.0, "end": 9e9},
    }
    ju.open_run(
        "template",
        "Nightly",
        "Nightly",
        "schedule",
        ["nightly-1"],
        now=1000.0,
        meter=ju.meter_reading(live0, 1000.0),
    )
    insts = {"nightly-1": Inst("nightly-1"), "other": Inst("other")}
    toks = {"other": {"in": 100, "cost": 1.0}, "nightly-1": {"in": 0, "cost": 0.0}}
    # First look: both working; the fleet baseline is taken (job at 0).
    assert (
        _tick(1030.0, insts, {"nightly-1": "working", "other": "working"}, toks, None)
        == []
    )
    run = ju.load()["open"][0]
    assert run["shared"] is True and run["fleet_before"] == {
        "other": {"cost": 1.0, "tokens": 100.0}
    }
    toks = {"other": {"in": 400, "cost": 4.0}, "nightly-1": {"in": 300, "cost": 1.0}}
    assert (
        _tick(1600.0, insts, {"nightly-1": "idle", "other": "working"}, toks, None)
        == []
    )
    # Settled: the meter is read (once) and the run closes.
    live1 = {
        "session": {"percent_used": 18.0, "end": 9e9},
        "weekly": {"percent_used": 32.0, "end": 9e9},
    }
    closed = _tick(
        1600.0 + ju.SETTLE_S,
        insts,
        {"nightly-1": "idle", "other": "working"},
        toks,
        live1,
    )
    assert len(closed) == 1
    rec = closed[0]
    assert rec["duration_s"] == 600.0 and rec["how"] == "finished"
    assert rec["share"] == 0.25  # 1.0 of (3.0 other + 1.0 job)
    assert rec["session_pct"] == 2.0 and rec["weekly_pct"] == 0.5
    data = ju.load()
    assert data["open"] == [] and len(data["jobs"]["template:nightly"]["runs"]) == 1


def test_open_run_survives_a_restart(tmp_path):
    ju.open_run(
        "route",
        "p_1",
        "Sweep",
        "schedule",
        ["sweep-1"],
        flight="f1",
        now=0.0,
        meter=meter(1.0, 1.0),
    )
    # A new process reads the same file: the run is still open and the
    # next tick closes it when its flight has landed.
    raw = json.loads(open(ju.store_path()).read())
    assert len(raw["open"]) == 1
    insts = {"sweep-1": Inst("sweep-1")}
    closed = _tick(
        700.0,
        insts,
        {"sweep-1": "idle"},
        {"sweep-1": {"in": 50}},
        {"session": {"percent_used": 2.0}, "weekly": {"percent_used": 1.5}},
        flight={"state": "done", "session": "sweep-1"},
    )
    assert closed[0]["how"] == "flight_done" and closed[0]["session_pct"] == 1.0


def test_other_agent_never_reads_the_meter():
    ju.open_run("template", "codexy", "codexy", "manual", ["c-1"], now=0.0, meter=None)

    def no_meter():
        raise AssertionError("meter read for a non-Claude run")

    insts = {"c-1": Inst("c-1", program="codex")}
    closed = ju.tick(
        10.0,
        instances=insts,
        activities={},
        turn_ended=lambda t: 0.0,
        flight_of=lambda f: None,
        live_meter=no_meter,
        tokens_of=lambda inst: {"in": 7, "out": 3},
        is_claude=lambda inst: False,
    )
    assert closed == []  # it never worked yet
    closed = ju.tick(
        20.0,
        instances={},
        activities={},
        turn_ended=lambda t: 0.0,
        flight_of=lambda f: None,
        live_meter=no_meter,
        tokens_of=lambda inst: {},
        is_claude=lambda inst: False,
    )
    rec = closed[0]
    assert rec["how"] == "closed" and rec["metered"] is False
    assert rec["tokens"]["total"] == 10 and rec["weekly_pct"] is None


def test_tick_with_nothing_open_reads_nothing():
    def boom(*a):
        raise AssertionError("read with nothing open")

    assert (
        ju.tick(0.0, instances=None, activities=None, live_meter=boom, tokens_of=boom)
        == []
    )


def test_runs_are_capped_per_job():
    data_runs = [{"id": str(i), "duration_s": 1} for i in range(ju.RUNS_MAX)]
    with ju._writing() as data:
        data["jobs"]["template:x"] = {
            "kind": "template",
            "key": "x",
            "name": "x",
            "runs": data_runs,
        }
    ju.open_run("template", "x", "x", "manual", [], now=0.0, meter=None)
    _tick(ju.NEVER_BUSY_S + 1, {}, {}, {}, None)
    _tick(ju.NEVER_BUSY_S + 1 + ju.SETTLE_S, {}, {}, {}, None)
    runs = ju.load()["jobs"]["template:x"]["runs"]
    assert len(runs) == ju.RUNS_MAX and runs[-1]["id"] == str(ju.RUNS_MAX - 2)


# --------------------------------------------------------------------------- #
# Hook-ups and routes
# --------------------------------------------------------------------------- #
def test_template_fire_opens_a_run(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(tmp_path / "tpl.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATE_RUNS_FILE", str(tmp_path / "runs.json"))
    from backend.web.addons import templates as _t

    monkeypatch.setattr(_t, "_agent_installed", lambda program: True)
    monkeypatch.setattr(_t, "_github_connected", lambda: True)

    async def create(payload):
        return 202, {"title": payload["title"]}

    tpl = {
        "name": "Nightly",
        "repo_path": str(tmp_path),
        "prompt": "go",
        "in_place": True,
    }
    status, body = asyncio.run(
        ts.fire(tpl, "manual", create=create, taken=lambda t: False)
    )
    assert status == 202
    run = ju.load()["open"][0]
    assert run["job"] == "template:nightly" and run["sessions"] == [body["title"]]
    assert run["trigger"] == "manual"


def test_route_fire_opens_a_run(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))

    async def start(body):
        return {"id": "f9", "session": "sweep-1"}

    plan = {"id": "p_Sweep", "name": "Sweep"}
    status, _ = asyncio.run(ts.fire_flight(plan, "schedule", now=5.0, start=start))
    assert status == 202
    run = ju.load()["open"][0]
    assert run["job"] == "route:p_sweep" and run["flight"] == "f9"
    assert run["sessions"] == ["sweep-1"] and run["name"] == "Sweep"


def test_routes_list_and_one(monkeypatch):
    monkeypatch.setattr(
        ju,
        "scheduled_jobs",
        lambda: [
            {
                "id": "template:nightly",
                "kind": "template",
                "key": "nightly",
                "name": "Nightly",
                "schedule": {"at": "21:00", "days": "weekdays"},
                "schedule_text": "Weekdays at 21:00",
            }
        ],
    )
    r = client.get("/api/job-usage")
    assert r.status_code == 200
    job = r.json()["jobs"][0]
    assert job["id"] == "template:nightly" and job["runs"] == 0
    assert job["runs_per_week"] == 5.0 and job["recent"] == []
    ju.open_run(
        "template", "nightly", "Nightly", "manual", [], now=0.0, meter=meter(1.0, 1.0)
    )
    _tick(ju.NEVER_BUSY_S + 1, {}, {}, {}, None)
    _tick(ju.NEVER_BUSY_S + 1 + ju.SETTLE_S, {}, {}, {}, None)
    job = client.get("/api/job-usage").json()["jobs"][0]
    assert job["runs"] == 1 and len(job["recent"]) == 1
    one = client.get("/api/job-usage/template:Nightly")
    assert one.status_code == 200 and len(one.json()["runs"]) == 1
    assert client.get("/api/job-usage/template:nope").status_code == 404


def test_a_renamed_session_stays_in_its_open_run():
    ju.open_run(
        "template",
        "nightly",
        "Nightly",
        "schedule",
        ["old-name"],
        now=0.0,
        meter=meter(1.0, 1.0),
    )
    assert ju.rename_session("old-name", "new-name") == 1
    assert ju.load()["open"][0]["sessions"] == ["new-name"]
    assert ju.rename_session("old-name", "other") == 0


# --------------------------------------------------------------------------- #
# The account a run ran on (SPEC §13.2 pools, T-127)
# --------------------------------------------------------------------------- #
class PInst(Inst):
    def __init__(self, title, profile="", program="claude"):
        super().__init__(title, program)
        self.ProfileId = profile


def _acct_tick(now, insts, acts, toks, meters, own=None, cached=None):
    """A tick where each session's account is its ProfileId ("" = own)."""

    def own_meter():
        if own is None:
            raise AssertionError("read the own login's meter for a pooled run")
        return own

    return ju.tick(
        now,
        instances=insts,
        activities=acts,
        turn_ended=lambda t: 0.0,
        flight_of=lambda fid: None,
        live_meter=own_meter,
        tokens_of=lambda inst: toks.get(inst.Title, {}),
        is_claude=lambda inst: inst.Program == "claude",
        account_of=lambda inst: inst.ProfileId or ju.OWN_LOGIN,
        account_meter=lambda acc: meters.get(acc),
        cached_meter=lambda: cached,
    )


def _live(five, week):
    return {
        "session": {"percent_used": five, "end": 9e9},
        "weekly": {"percent_used": week, "end": 9e9},
    }


def test_a_run_records_its_account_and_reads_that_accounts_meter(monkeypatch):
    monkeypatch.setattr(ju, "_account_label", lambda acc: acc.capitalize())
    # Started with no account known: the start reading is the own login's.
    ju.open_run("template", "Nightly", "Nightly", "schedule", ["n-1"], now=1000.0)
    run = ju.load()["open"][0]
    assert run["meter_account"] == ju.OWN_LOGIN and run["account"] == ""
    insts = {
        "n-1": PInst("n-1", "work"),
        "mine": PInst("mine", ""),  # on the own login: another meter
        "pal": PInst("pal", "work"),  # on Work too: shares the meter
    }
    toks = {
        "mine": {"in": 900, "cost": 9.0},
        "pal": {"in": 100, "cost": 1.0},
        "n-1": {"in": 0, "cost": 0.0},
    }
    meters = {"work": _live(10.0, 30.0)}
    acts = {"n-1": "working", "mine": "working", "pal": "working"}
    assert _acct_tick(1030.0, insts, acts, toks, meters) == []
    run = ju.load()["open"][0]
    # First look: the account is Work, and "before" was taken again from it.
    assert run["account"] == "work" and run["accounts"] == ["work"]
    assert run["meter_account"] == "work"
    assert run["meter_before"]["session"] == 10.0
    # The fleet baseline holds only Work's other sessions.
    assert run["fleet_before"] == {"pal": {"cost": 1.0, "tokens": 100.0}}
    toks = {
        "mine": {"in": 9000, "cost": 90.0},
        "pal": {"in": 400, "cost": 4.0},
        "n-1": {"in": 300, "cost": 1.0},
    }
    acts = {"n-1": "idle", "mine": "working", "pal": "working"}
    _acct_tick(1600.0, insts, acts, toks, meters)
    meters = {"work": _live(18.0, 32.0)}
    closed = _acct_tick(1600.0 + ju.SETTLE_S, insts, acts, toks, meters)
    rec = closed[0]
    assert rec["account"] == "work" and rec["account_label"] == "Work"
    # Share = 1.0 of (3.0 pal + 1.0 job) on Work; the own login's 81.0 of
    # extra work does not dilute it.
    assert rec["share"] == 0.25
    assert rec["session_pct"] == 2.0 and rec["weekly_pct"] == 0.5
    short = ju.summaries(scheduled=[])["jobs"][0]["last"]
    assert short["account"] == "work" and short["account_label"] == "Work"


def test_own_login_run_keeps_the_machine_meter():
    ju.open_run(
        "template",
        "x",
        "x",
        "manual",
        ["o-1"],
        now=0.0,
        meter=ju.meter_reading(_live(5.0, 5.0), 0.0),
    )
    insts = {"o-1": PInst("o-1", "")}
    _acct_tick(10.0, insts, {"o-1": "working"}, {}, {})
    run = ju.load()["open"][0]
    assert run["account"] == ju.OWN_LOGIN
    assert run["meter_before"]["session"] == 5.0  # not taken again
    _acct_tick(20.0, insts, {"o-1": "idle"}, {}, {})
    closed = _acct_tick(
        20.0 + ju.SETTLE_S, insts, {"o-1": "idle"}, {}, {}, own=_live(7.0, 6.0)
    )
    assert closed[0]["account"] == ju.OWN_LOGIN
    assert closed[0]["session_pct"] == 2.0 and closed[0]["weekly_pct"] == 1.0


def test_a_run_that_switched_accounts_has_no_percents():
    ju.open_run(
        "template",
        "x",
        "x",
        "manual",
        ["s-1"],
        now=0.0,
        account="personal",
        meter=ju.meter_reading(_live(90.0, 50.0), 0.0),
    )
    run = ju.load()["open"][0]
    assert run["account"] == "personal" and run["meter_account"] == "personal"
    inst = PInst("s-1", "personal")
    insts = {"s-1": inst}
    meters = {"personal": _live(99.0, 50.0), "work": _live(10.0, 20.0)}
    _acct_tick(10.0, insts, {"s-1": "working"}, {}, meters)
    inst.ProfileId = "work"  # it hit its limit and continued on Work
    _acct_tick(20.0, insts, {"s-1": "working"}, {}, meters)
    _acct_tick(30.0, insts, {"s-1": "idle"}, {}, meters)
    closed = _acct_tick(30.0 + ju.SETTLE_S, insts, {"s-1": "idle"}, {}, meters)
    rec = closed[0]
    assert rec["switched"] is True and rec["accounts"] == ["personal", "work"]
    assert rec["account"] == "personal"
    assert rec["session_pct"] is None and rec["weekly_pct"] is None


def test_account_meter_never_fetches(monkeypatch):
    from backend.providers import claude_usage_api as api

    calls = []

    def reading(pid, config_dir=None, fetch=False):
        calls.append((pid, fetch))
        return {
            "session": {"percent_used": 3.0},
            "fetched_at": __import__("time").time(),
        }

    monkeypatch.setattr(api, "account_reading", reading)
    assert ju._account_meter("work")["session"]["percent_used"] == 3.0
    assert calls == [("work", False)]
    # A reading older than the meter's age is not used.
    monkeypatch.setattr(
        api, "account_reading", lambda *a, **k: {"session": {}, "fetched_at": 1.0}
    )
    assert ju._account_meter("work") is None


def test_account_of_and_label(monkeypatch):
    from backend.config import settings as Sx

    monkeypatch.delenv("MINDFLOCK_AUTH_PROFILE", raising=False)
    Sx.invalidate()
    Sx.set_auth_profiles(
        [dict(id="work", label="Work", kind="account", provider="claude")]
    )
    try:
        assert ju._account_of(PInst("a", "work")) == "work"
        assert ju._account_of(PInst("b", "default")) == ju.OWN_LOGIN
        assert ju._account_of(PInst("c", "")) == ju.OWN_LOGIN
        assert ju._account_label("work") == "Work"
        assert ju._account_label(ju.OWN_LOGIN) == "your own login"
        assert ju._account_label("") == ""
    finally:
        Sx.invalidate()


def test_open_run_on_a_known_account_reads_its_cached_meter(monkeypatch):
    def own():
        raise AssertionError("read the own login's meter for Work")

    monkeypatch.setattr(ju, "_cached_meter", own)
    monkeypatch.setattr(
        ju, "_account_meter", lambda acc: _live(42.0, 7.0) if acc == "work" else None
    )
    run = ju.open_run("template", "x", "x", "manual", ["w"], now=0.0, account="work")
    assert run["account"] == "work" and run["meter_before"]["session"] == 42.0
