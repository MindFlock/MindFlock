"""Unattended runs that didn't succeed (core.unattended): the reason, one
notification per run (across retries, restarts and devices), the watchdog,
the Schedule's health, and where each start's failure is reported. Fakes
only: tmp stores (conftest), fake rows, fake peers — never a real device."""

from __future__ import annotations

import asyncio
import time

import pytest

from backend.web.core import events
from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core import unattended as U

NOW = time.time()


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setattr(U, "this_device", lambda: "laptop")
    monkeypatch.setattr(U, "_row_for", lambda title: None)
    U._CACHE.update(sig=None, data=None)
    yield


@pytest.fixture
def bus(monkeypatch):
    seen = []
    unsub = events.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    try:
        unsub()
    except Exception:  # noqa: BLE001
        pass


def _named(seen, name):
    return [e for e in seen if e["event"] == name]


def _plan():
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
                    "kind": "command",
                    "title": "Run the tests",
                    "config": {"command": "pytest"},
                },
            ],
        }
    )


def _fly(by="schedule", session="s"):
    return F.take_off(_plan(), session=session, by=by)


def _halt(
    fid,
    sid="s2",
    why="exited 1: collected 43\nFAILED test_x\n== 2 failed, 41 passed in 3.1s ==",
):
    def fn(f):
        f["cursor"] = [s["id"] for s in f["steps"]].index(sid)
        f["state"] = "halted"
        f["reason"] = why
        f["step_states"][sid]["state"] = "failed"
        f["step_states"][sid]["note"] = why

    return F.mutate(fid, fn)


# --------------------------------------------------------------------------- #
# The reason
# --------------------------------------------------------------------------- #
def test_a_signed_out_claude_screen_is_said_with_the_device_and_fix():
    row = {
        "title": "s",
        "program": "claude",
        "activity": "clarify",
        "activity_since": NOW - 300,
        "asking": {
            "kind": "dialog",
            "text": "Select login method:\n❯ 1. Claude account with subscription",
        },
    }
    r = U.session_reason(row, "ethans-mac-mini", NOW)
    assert r["code"] == "signed_out"
    assert r["text"] == "Couldn't start: Claude is logged out on ethans-mac-mini"
    assert r["fix"] == "Log in there, then Run it again"


def test_the_signed_out_patterns_are_the_providers_not_the_engines():
    # The same words on a CLI that never declared them are just a prompt.
    row = {
        "program": "aider",
        "activity": "clarify",
        "activity_since": NOW - 30,
        "asking": {"kind": "dialog", "text": "Select login method:"},
    }
    assert U.session_reason(row, "", NOW) is None


def test_turn_failures_and_limits_and_an_unanswered_prompt():
    auth = {
        "program": "claude",
        "activity": "idle",
        "turn_failure": {"kind": "auth", "message": "Invalid API key"},
    }
    assert U.session_reason(auth, "", NOW)["code"] == "signed_out"
    bill = {
        "program": "claude",
        "activity": "idle",
        "turn_failure": {"kind": "billing", "message": "credit balance too low"},
    }
    assert "billing" in U.session_reason(bill, "", NOW)["text"]
    assert (
        U.session_reason({"program": "claude", "activity": "limit"}, "", NOW)["code"]
        == "usage_limit"
    )
    fresh = {
        "program": "claude",
        "activity": "clarify",
        "activity_since": NOW - 60,
        "asking": {"kind": "dialog", "text": "Allow edit?"},
    }
    assert U.session_reason(fresh, "", NOW) is None  # not long enough yet
    old = dict(fresh, activity_since=NOW - U.DIALOG_GRACE_S - 1)
    r = U.session_reason(old, "", NOW)
    assert r["code"] == "dialog" and "Allow edit?" in r["text"]
    started = {"program": "claude", "start_failed": {"error": "tmux died", "at": NOW}}
    assert U.session_reason(started, "", NOW)["text"] == "Couldn't start: tmux died"


def test_a_start_guard_give_up_feeds_the_reason():
    row = {
        "program": "claude",
        "agent_start": {
            "state": "gave_up",
            "text": "Couldn't start: Windows drive not answering",
            "detail": "Restart WSL",
            "cause": "io_error",
        },
    }
    r = U.session_reason(row, "", NOW)
    assert r["code"] == "start_failed" and r["fix"] == "Restart WSL"
    assert r["source"] == "start_guard:io_error"


def test_a_failed_command_stop_says_which_stop_what_and_the_exit_code():
    f = _halt(_fly()["id"])
    r = U.step_reason(f)
    assert r["text"] == "Run the tests failed: 2 failed, 41 passed (exit 1)"
    assert r["step"] == "Run the tests"
    assert r["retry"] == "Run it again runs “Run the tests” again"


def _aged(f, at, **kw):
    """``f`` as if nothing had moved since ``at`` (history, updated, the
    current stop's start)."""
    states = {
        k: dict(v, since=at, detail=dict(v.get("detail") or {}, phase_since=0))
        for k, v in (f.get("step_states") or {}).items()
    }
    return dict(
        f, started=at, updated=at, history=[{"at": at}], step_states=states, **kw
    )


def test_a_stall_is_measured_against_the_routes_usual_length():
    f = _fly()
    old = _aged(f, NOW - 5000, plan_id="p")
    done = [
        {"plan_id": "p", "state": "done", "started": 0, "finished": 600},
        {"plan_id": "p", "state": "done", "started": 1000, "finished": 1700},
    ]
    idle = {"title": "s", "activity": "idle"}
    r = U.stall_reason(old, done, NOW, idle)
    assert r is not None and r["code"] == "stalled" and "usually takes" in r["text"]
    assert U.stall_reason(_aged(f, NOW - 600, plan_id="p"), done, NOW, idle) is None


# --------------------------------------------------------------------------- #
# One notification per run
# --------------------------------------------------------------------------- #
def test_a_run_is_told_once_across_polls_retries_and_restarts(bus):
    reason = U.make_reason("step_failed", "Run the tests failed", at=NOW)
    assert U.report("flight:f1", kind="flight", name="P", reason=reason) is not None
    assert U.report("flight:f1", kind="flight", name="P", reason=reason) is None
    U._CACHE.update(sig=None, data=None)  # a restart: only the file remains
    assert U.report("flight:f1", kind="flight", name="P", reason=reason) is None
    assert len(_named(bus, "run.unattended_failed")) == 1
    U.clear("flight:f1", "succeeded")
    assert len(_named(bus, "run.unattended_cleared")) == 1
    # A NEW failure after it cleared is news again.
    later = U.make_reason("step_failed", "again", at=time.time() + 5)
    assert U.report("flight:f1", kind="flight", name="P", reason=later) is not None


def test_a_halted_unattended_route_raises_one_item_and_covers_finished(bus):
    f = _fly()
    before = F.get(f["id"])
    after = _halt(f["id"])
    D._announce(before, after)
    failed = _named(bus, "run.unattended_failed")
    assert len(failed) == 1
    data = failed[0]["data"]
    assert data["reason"]["text"].startswith("Run the tests failed")
    assert data["title"] == "Scheduled run of “Weekly blog post” didn't succeed"
    fin = _named(bus, "flight.finished")
    assert fin and fin[0]["data"]["covered_by"] == "unattended_failed"
    # The reason rides the session row's flight.
    assert F.row_dto("s")["failure"]["text"].startswith("Run the tests failed")
    # A second pass over the same halt says nothing new.
    D._announce(after, F.get(f["id"]))
    assert len(_named(bus, "run.unattended_failed")) == 1


def test_a_persons_own_route_is_not_an_unattended_alert(bus):
    f = _fly(by="user")
    D._announce(F.get(f["id"]), _halt(f["id"]))
    assert _named(bus, "run.unattended_failed") == []
    assert "covered_by" not in _named(bus, "flight.finished")[0]["data"]


def test_success_on_retry_clears_the_item(bus):
    f = _fly()
    D._announce(F.get(f["id"]), _halt(f["id"]))
    before = F.get(f["id"])
    done = F.mutate(f["id"], lambda x: x.update(state="done", finished=time.time()))
    D._announce(before, done)
    assert len(_named(bus, "run.unattended_cleared")) == 1
    assert U.get("flight:" + f["id"])["state"] == "cleared"


def test_an_agent_that_never_ran_is_caught_while_the_route_still_flies(bus):
    f = _fly()
    rows = {
        "s": {
            "title": "s",
            "program": "claude",
            "activity": "clarify",
            "activity_since": NOW - 120,
            "asking": {"kind": "dialog", "text": "Select login method:"},
        }
    }
    raised = U.scan_flights(NOW, F.list_flights(), rows)
    assert len(raised) == 1 and raised[0]["reason"]["code"] == "signed_out"
    assert raised[0]["reason"]["step"] == "Write this week's post"
    assert U.scan_flights(NOW + 60, F.list_flights(), rows) == []  # once
    # Logged in: the agent works again → the item goes.
    rows["s"] = {"title": "s", "program": "claude", "activity": "working"}
    U.scan_flights(NOW + 120, F.list_flights(), rows)
    assert U.get("flight:" + f["id"])["state"] == "cleared"


# --------------------------------------------------------------------------- #
# The notify addon: one notification, the right device pushes
# --------------------------------------------------------------------------- #
def test_the_push_is_the_owning_devices_and_covered_rules_stay_quiet():
    from backend.web.addons import notify

    rule = next(r for r in notify.NOTIFY_RULES if r["id"] == "unattended_failed")
    assert rule["default_enabled"] is True
    assert rule["label"] == "An automatic run didn't succeed"
    fin = next(r for r in notify.NOTIFY_RULES if r["id"] == "flight_finished")
    assert notify._own_push(fin, {"covered_by": "unattended_failed"}) is False
    assert notify._own_push(fin, {}) is True
    assert (
        notify._own_push(rule, {"covered_by": "unattended_failed", "push": True})
        is True
    )
    assert notify._own_push(rule, {"push": False}) is False
    env = {
        "event": "run.unattended_failed",
        "session": "",
        "data": {"title": "T", "detail": "D"},
    }
    assert notify._fill(rule["title"], env) == "T"
    assert notify._fill(rule["body"], env) == "D"


# --------------------------------------------------------------------------- #
# Linked devices
# --------------------------------------------------------------------------- #
def test_another_devices_item_is_adopted_once_without_a_push(bus):
    theirs = {
        "key": "flight:f_mac",
        "kind": "flight",
        "name": "Weekly blog post",
        "by": "schedule",
        "session": "are-drafting-week-s-post",
        "flight": "f_mac",
        "state": "open",
        "origin": "ethans-mac-mini",
        "reason": U.make_reason(
            "signed_out",
            "Couldn't start: Claude is logged out on ethans-mac-mini",
            at=NOW,
        ),
    }
    assert len(U.adopt_remote("ethans-mac-mini", [theirs], NOW)) == 1
    # The next poll, and a third device relaying the same run: nothing new.
    assert U.adopt_remote("ethans-mac-mini", [theirs], NOW + 60) == []
    assert U.adopt_remote("ml-rig", [dict(theirs)], NOW + 61) == []
    ev = _named(bus, "run.unattended_failed")
    assert len(ev) == 1
    assert ev[0]["data"]["push"] is False
    assert ev[0]["data"]["session"] == "ethans-mac-mini::are-drafting-week-s-post"
    # It is not "mine": this device never relays it back out.
    assert U.items(mine=True) == []
    U.adopt_remote("ethans-mac-mini", [dict(theirs, state="cleared")], NOW + 120)
    # Kept under its device's name: never a key this device could raise.
    assert U.get("flight:f_mac") is None
    assert U.get("ethans-mac-mini::flight:f_mac")["state"] == "cleared"


def test_scan_remote_polls_each_fleet_member_only(monkeypatch):
    """Only fleet members (core.remote.fleet_devices) are asked: a gate-off
    tailnet node that merely counts as "connected" is never polled."""
    from backend.web.core import remote

    asked = []

    async def fake_get(dev, path, timeout=3.0, **kw):
        asked.append((dev["key"], path))
        return 200, {
            "items": [
                {
                    "key": "plan:p:1",
                    "kind": "plan",
                    "name": "Nightly",
                    "state": "open",
                    "origin": dev["key"],
                    "reason": {"code": "refused", "text": "Couldn't start: no folder"},
                }
            ]
        }

    monkeypatch.setattr(
        remote, "connected_devices", lambda: [{"key": "mini"}, {"key": "stranger"}]
    )
    monkeypatch.setattr(remote, "fleet_devices", lambda: [{"key": "mini"}])
    monkeypatch.setattr(remote, "get_json", fake_get)
    raised = asyncio.run(U.scan_remote(NOW))
    assert asked == [("mini", "/api/unattended?mine=1&cleared=1")]
    assert raised[0]["device"] == "mini" and raised[0]["reason"]["device"] == "mini"


# --------------------------------------------------------------------------- #
# The missed-run watchdog
# --------------------------------------------------------------------------- #
DAILY = {"at": "09:00", "days": "daily"}


def _day_slot(back_days=1):
    import datetime as dt

    from backend.web.core import template_schedule as ts

    day = dt.date.fromtimestamp(NOW) - dt.timedelta(days=back_days)
    return ts.slot_epoch(day, DAILY)


@pytest.mark.parametrize("minute", [-10, 0, 1, 11, 14, 16, 180])
def test_a_missed_daily_run_is_counted_right_after_its_next_hour(minute):
    """Between 9:00 and 9:15 yesterday's 9:00 still counts."""
    due = _day_slot(0)
    now = due + minute * 60
    rec = {"armed_at": now - 3 * 86400, "history": []}
    assert len(U.missed_dues(DAILY, rec, now)) == 1


def test_missed_dues_counts_due_times_with_no_run():
    armed = NOW - 3 * 86400
    rec = {"armed_at": armed, "history": []}
    missed = U.missed_dues(DAILY, rec, NOW)
    first = NOW - U.MISSED_LATE_S - U.MISSED_WINDOW_S
    assert missed and all(first <= d <= NOW for d in missed)
    ran = {"armed_at": armed, "history": [{"at": d + 30} for d in missed]}
    assert U.missed_dues(DAILY, ran, NOW) == []
    assert U.missed_dues(dict(DAILY, paused=True), rec, NOW) == []
    assert U.missed_dues(DAILY, {"armed_at": NOW - 60}, NOW) == []  # set just now
    assert U.missed_dues(dict(DAILY, skip_until=NOW), rec, NOW) == []


def _up_since(start, now):
    """Scan times of a device that was up the whole time."""
    return [start + i * 60 for i in range(int((now - start) // 60) + 1)]


def test_the_watchdog_raises_one_didnt_start_item_per_schedule(bus, monkeypatch):
    """A due time missed while this device WAS up is the schedule's own
    failure: its item, pushed."""
    boot = NOW - 4 * 86400
    up = dict(prev_alive=boot - 60, boot_at=boot, ticks=_up_since(boot, NOW + 7200))
    sched = [
        (
            "template",
            "weekly post",
            "Weekly post",
            DAILY,
            {"armed_at": NOW - 3 * 86400, "history": []},
        )
    ]
    raised = U.scan_missed(NOW, schedules=sched, here=True, **up)
    assert len(raised) == 1
    item = raised[0]
    assert item["key"] == "missed:template:weekly post"
    assert item["reason"]["code"] == "missed" and item["push"] is True
    assert "the schedule didn't start it" in item["reason"]["text"]
    assert item["action"] == {"kind": "run_template", "template": "Weekly post"}
    assert U.scan_missed(NOW + 3600, schedules=sched, here=True, **up) == []  # once
    # It ran since: the item goes.
    ran = [
        (
            "template",
            "weekly post",
            "Weekly post",
            DAILY,
            {
                "armed_at": NOW - 3 * 86400,
                "history": [
                    # Up to the scan's own time: between about 7 and 9 in the
                    # morning a due time falls inside those two hours.
                    {"at": d + 1}
                    for d in U.due_times(DAILY, NOW - 3 * 86400, NOW + 7200)
                ],
            },
        )
    ]
    U.scan_missed(NOW + 7200, schedules=ran, here=True, **up)
    assert U.get("missed:template:weekly post")["state"] == "cleared"


def test_an_asleep_computer_is_named_as_the_reason():
    due = NOW - 3600
    why = U.why_missed(due, {}, NOW - 86400, [due - 600, due + 1800])
    assert why.startswith("this computer was asleep")


def test_another_device_says_when_the_one_that_runs_schedules_was_offline(bus):
    sched = [
        ("plan", "p1", "Nightly", DAILY, {"armed_at": NOW - 3 * 86400, "history": []})
    ]
    up = U.scan_missed(
        NOW,
        schedules=sched,
        here=False,
        runner="ethans-mac-mini",
        runner_seen=lambda n: (True, NOW),
    )
    assert up == []  # it is up: it tells for itself
    down = U.scan_missed(
        NOW,
        schedules=sched,
        here=False,
        runner="ethans-mac-mini",
        runner_seen=lambda n: (False, NOW - 2 * 86400),
        first_watcher=False,
    )
    assert len(down) == 1
    assert down[0]["reason"]["code"] == "device_offline"
    assert "ethans-mac-mini was offline" in down[0]["reason"]["text"]
    assert down[0]["push"] is False  # another device pushes it
    assert _named(bus, "run.unattended_failed")[0]["data"]["title"].endswith(
        "didn't start"
    )


# --------------------------------------------------------------------------- #
# Health, and where each start's failure is reported
# --------------------------------------------------------------------------- #
def test_health_of_a_saved_routes_last_run(monkeypatch):
    f = _fly()
    D._announce(F.get(f["id"]), _halt(f["id"]))
    rec = {
        "armed_at": NOW - 60,
        "history": [
            {"at": NOW - 30, "trigger": "schedule", "flight": f["id"], "session": "s"}
        ],
    }
    h = U.health("plan", "p", DAILY, rec, NOW)
    assert h["state"] == "failed" and "Run the tests failed" in h["text"]
    err = {
        "armed_at": NOW - 60,
        "history": [{"at": NOW - 30, "trigger": "schedule", "error": "no folder"}],
    }
    assert U.health("plan", "p", DAILY, err, NOW)["state"] == "did_not_start"
    skipped = {"armed_at": NOW - 60, "history": [{"at": NOW - 30, "skipped": "busy"}]}
    assert U.health("plan", "p", DAILY, skipped, NOW)["state"] == "skipped"
    missed = {"armed_at": NOW - 3 * 86400, "history": []}
    assert U.health("template", "t", DAILY, missed, NOW)["missed"] >= 1


def test_a_refused_scheduled_template_run_raises_an_item(bus, monkeypatch):
    from backend.web.addons import templates as T
    from backend.web.core import template_schedule as ts

    monkeypatch.setattr(
        T,
        "launch_refusal",
        lambda tpl: {
            "error": "no_folder",
            "reason": "folder",
            "detail": "this template has no folder",
        },
    )
    monkeypatch.setattr(T, "record_refused_run", lambda *a, **k: None)
    status, _ = asyncio.run(ts.fire({"name": "Weekly post"}, "schedule", now=NOW))
    assert status == 409
    item = _named(bus, "run.unattended_failed")[0]["data"]
    assert item["reason"]["code"] == "folder_missing"
    assert item["action"] == {"kind": "run_template", "template": "Weekly post"}
    failed = _named(bus, "template.run_failed")[0]["data"]
    assert failed["covered_by"] == "unattended_failed"
    # Run now (a person's click) is the clicker's toast, not an alert.
    asyncio.run(ts.fire({"name": "Weekly post"}, "manual", now=NOW + 1))
    assert len(_named(bus, "run.unattended_failed")) == 1


def test_a_scheduled_route_that_cannot_take_off_raises_an_item(bus):
    from backend.web.core import template_schedule as ts

    async def boom(body):
        raise F.FlightError("start_failed", 409, "the folder /gone is not there")

    plan = {"id": "p_x", "name": "Nightly"}
    status, _ = asyncio.run(ts.fire_flight(plan, "schedule", now=NOW, start=boom))
    assert status == 409
    item = _named(bus, "run.unattended_failed")[0]["data"]
    assert item["key"] == "plan:p_x:%d" % int(NOW)
    assert item["reason"]["code"] == "folder_missing"


def test_a_watched_branch_that_cannot_be_read_alerts_after_a_while(bus, monkeypatch):
    from backend.web.core import flight_triggers as FT

    monkeypatch.setattr(FT, "default_branch", lambda repo: "main")
    monkeypatch.setattr(FT, "fetch_tip", lambda repo, b: "")
    plan = {
        "id": "p_w",
        "name": "On push",
        "trigger": {"kind": "main_push", "repo": "/r"},
    }
    row: dict = {}
    asyncio.run(FT._tick_plan(plan, row, NOW, None, None))
    assert _named(bus, "run.unattended_failed") == []  # a blip is not news
    asyncio.run(FT._tick_plan(plan, row, NOW + FT.TRIGGER_ERROR_ALERT_S, None, None))
    assert (
        _named(bus, "run.unattended_failed")[0]["data"]["reason"]["code"]
        == "trigger_error"
    )
    monkeypatch.setattr(FT, "fetch_tip", lambda repo, b: "abc")
    asyncio.run(
        FT._tick_plan(plan, row, NOW + FT.TRIGGER_ERROR_ALERT_S + 60, None, None)
    )
    assert U.get("trigger:p_w")["state"] == "cleared"


def test_the_pipelines_failed_ticket_is_an_item_and_a_later_success_clears_it():
    import datetime as dt

    at = dt.datetime.fromtimestamp(NOW - 600).isoformat()
    ledger = [
        {
            "story_id": "sc-1",
            "status": "failed",
            "failure_reason": "branch is checked out elsewhere",
            "processed_at": at,
            "auto": True,  # the pipeline's own start
        }
    ]
    raised = U.scan_pipeline(NOW, ledger)
    assert (
        raised[0]["reason"]["code"] == "ticket_failed" and raised[0]["by"] == "intake"
    )
    assert U.scan_pipeline(NOW, ledger) == []
    ledger.append({"story_id": "sc-1", "status": "completed", "processed_at": at})
    U.scan_pipeline(NOW, ledger)
    assert U.get("ticket:sc-1")["state"] == "cleared"


def test_the_outbox_lists_items_that_have_no_route_card():
    from backend.web.core import outbox

    missed = {
        "key": "missed:plan:p1",
        "kind": "missed",
        "name": "Nightly",
        "by": "schedule",
        "state": "open",
        "at": NOW,
        "reason": {"text": "Didn't start at Mon 09:00"},
        "action": {"kind": "run_plan", "plan_id": "p1"},
    }
    route = dict(missed, key="flight:f1", kind="flight", flight="f1")
    out = outbox.build(
        [], [], {}, now=NOW, today_start=NOW - 3600, unattended=[missed, route]
    )
    rows = [w for w in out["groups"]["waiting"] if w["kind"] == "unattended"]
    assert len(rows) == 1
    assert rows[0]["actions"] == ["run_now", "dismiss"]
    assert rows[0]["reason"] == "Didn't start at Mon 09:00"
    assert rows[0]["text"] == "Scheduled run of “Nightly” didn't start"


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


def test_list_dismiss_and_run_it_now(client, monkeypatch):
    from backend.web.core import template_schedule as ts

    U.report(
        "missed:template:weekly post",
        kind="missed",
        name="Weekly post",
        reason=U.make_reason("missed", "Didn't start"),
        template="Weekly post",
        action={"kind": "run_template", "template": "Weekly post"},
    )
    U.report(
        "flight:f_other",
        kind="flight",
        name="X",
        reason=U.make_reason("step_failed", "x"),
        origin="mini",
        push=False,
    )
    body = client.get("/api/unattended").json()
    assert {i["key"] for i in body["items"]} == {
        "missed:template:weekly post",
        "flight:f_other",
    }
    mine = client.get("/api/unattended?mine=1").json()["items"]
    assert [i["key"] for i in mine] == ["missed:template:weekly post"]

    async def fake_run(name):
        assert name == "Weekly post"
        return 202, {"title": "weekly-post-dec15"}

    monkeypatch.setattr(ts, "run_template", fake_run)
    r = client.post("/api/unattended/missed:template:weekly post/run")
    assert r.status_code == 202 and r.json()["started"] == "weekly-post-dec15"
    assert U.get("missed:template:weekly post")["state"] == "cleared"
    assert client.post("/api/unattended/flight:f_other/run").status_code == 409
    assert client.post("/api/unattended/flight:f_other/dismiss").status_code == 200
    assert client.post("/api/unattended/flight:f_other/dismiss").status_code == 404


# --------------------------------------------------------------------------- #
# The CLI's schedule listings carry the same health
# --------------------------------------------------------------------------- #
def test_the_cli_lists_each_schedules_outcome_and_missed_runs(monkeypatch, capsys):
    from backend import cli, client

    health = {
        "state": "failed",
        "at": NOW - 3600,
        "text": "Failed: Couldn't start: Claude is logged out on ethans-mac-mini",
        "reason": {"text": "Couldn't start: Claude is logged out on ethans-mac-mini"},
        "missed": 2,
        "missed_at": NOW - 600,
    }
    answers = {
        "/api/templates": {
            "templates": [{"name": "Weekly post"}],
            "runs": {
                "weekly post": {"schedule_label": "Mondays at 09:00", "health": health}
            },
        },
        "/api/flights/plans": {
            "plans": [
                {
                    "id": "p1",
                    "name": "Nightly",
                    "trigger": {"kind": "schedule"},
                    "steps": [{}],
                    "runs": {
                        "schedule_label": "Every day at 02:00",
                        "health": dict(
                            health,
                            state="did_not_start",
                            missed=0,
                            reason={"text": "the folder /gone is not there"},
                        ),
                    },
                }
            ]
        },
    }
    monkeypatch.setattr(client, "discover", lambda *a, **k: "http://127.0.0.1:1")
    monkeypatch.setattr(client, "get", lambda base, path, timeout=None: answers[path])
    assert cli.main(["templates"]) == 0
    out = capsys.readouterr().out
    assert "OUTCOME" in out and "MISSED" in out
    assert "FAILED" in out and "Claude is logged out on ethans-mac-mini" in out
    assert "2 (last" in out
    assert cli.main(["flight", "plans"]) == 0
    out = capsys.readouterr().out
    assert "LAST OUTCOME" in out
    assert "DIDN'T START" in out and "the folder /gone is not there" in out
