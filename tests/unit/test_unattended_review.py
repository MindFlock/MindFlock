"""The independent review of unattended-run alerts (core.unattended): one
test per finding, each failing without its fix, plus the reviewer's open
questions and the principle that someone who never sets anything to start by
itself sees no change at all. Fakes only: tmp stores (conftest), fake rows,
fake devices — never a real device, tmux server or home."""

from __future__ import annotations

import asyncio
import os
import threading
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
    monkeypatch.setattr(U, "_PREV", {}, raising=False)
    U._CACHE.update(sig=None, data=None)
    yield


@pytest.fixture
def bus():
    seen = []
    unsub = events.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    unsub()


def _named(seen, name):
    return [e for e in seen if e["event"] == name]


def _plan(kinds=("agent", "command")):
    steps = [
        {"kind": k, "title": "Stop %d" % i, "config": _config(k)}
        for i, k in enumerate(kinds)
    ]
    return F.save_plan({"name": "Weekly blog post", "steps": steps})


def _config(kind):
    return {
        "agent": {"prompt": "x"},
        "command": {"command": "pytest"},
        "wait": {"minutes": 60},
        "you": {"text": "Check it"},
    }.get(kind, {})


def _halt(f):
    sid = f["steps"][-1]["id"]

    def fn(g):
        g["cursor"] = len(g["steps"]) - 1
        g["state"] = "halted"
        g["reason"] = "exited 1: 2 failed"
        g["step_states"][sid]["state"] = "failed"
        g["step_states"][sid]["note"] = "exited 1: 2 failed"

    return F.mutate(f["id"], fn)


def _aged(f, at, **kw):
    states = {
        k: dict(v, since=at, detail=dict(v.get("detail") or {}, phase_since=0))
        for k, v in (f.get("step_states") or {}).items()
    }
    return dict(
        f, started=at, updated=at, history=[{"at": at}], step_states=states, **kw
    )


def _reason(text="Run the tests failed", at=NOW, code="step_failed"):
    return U.make_reason(code, text, "Fix it", at=at)


# --------------------------------------------------------------------------- #
# 1. Items are adopted from fleet members only, and only their own
# --------------------------------------------------------------------------- #
def _remote(key="plan:p:1", origin="mini", **over):
    it = {
        "key": key,
        "kind": "plan",
        "name": "Nightly",
        "state": "open",
        "origin": origin,
        "session": "post",
        "reason": {"code": "refused", "text": "Couldn't start: no folder"},
    }
    it.update(over)
    return it


def test_a_device_may_only_relay_items_it_originated():
    assert U.adopt_remote("mini", [_remote(origin="laptop")], NOW) == []
    assert U.adopt_remote("mini", [_remote(origin="other")], NOW) == []
    (got,) = U.adopt_remote("mini", [_remote()], NOW)
    assert got["push"] is False and got["origin"] == "mini"
    assert got["session"] == "mini::post"


def test_a_device_cannot_clear_or_overwrite_this_devices_items():
    U.report("flight:f1", kind="flight", name="P", reason=_reason())
    # It claims the key as its own and "clears" it: nothing happens.
    U.adopt_remote("mini", [_remote(key="flight:f1", state="cleared")], NOW)
    assert U.get("flight:f1")["state"] == "open"
    U.adopt_remote(
        "mini",
        [_remote(key="flight:f1", reason={"code": "x", "text": "click evil.example"})],
        NOW,
    )
    assert U.get("flight:f1")["reason"]["text"] == "Run the tests failed"
    # Its own item it may clear.
    U.adopt_remote("mini", [_remote()], NOW)
    U.adopt_remote("mini", [_remote(state="cleared")], NOW)
    assert U.get("plan:p:1")["state"] == "cleared"


def test_every_adopted_field_is_checked_and_clipped():
    bad = [
        _remote(key="evil"),  # not one of our key shapes
        _remote(key="plan:\x07"),  # a control character
        _remote(kind="pwn"),
        _remote(session="other-mac::deep"),  # one hop only
        _remote(reason={"text": ""}),
    ]
    assert U.adopt_remote("mini", bad, NOW) == []
    (got,) = U.adopt_remote(
        "mini",
        [
            _remote(
                name="N" * 999 + "\x1b[31m",
                by="rootkit",
                reason={
                    "code": "refused",
                    "text": "token ghp_abcdefghijklmnopqrstuvwxyz0123456789 \x00",
                },
            )
        ],
        NOW,
    )
    assert len(got["name"]) <= 160 and "\x1b" not in got["name"]
    assert got["by"] == ""
    assert "ghp_" not in got["reason"]["text"] and "\x00" not in got["reason"]["text"]
    assert got["reason"]["device"] == "mini"


# --------------------------------------------------------------------------- #
# 2. Privacy: scrubbed words; generic pushes with agent words off
# --------------------------------------------------------------------------- #
def test_reason_words_are_scrubbed_of_credentials_before_they_go_anywhere(bus):
    secret = "https://x-access-token:ghp_abcdefghijklmnopqrstuvwxyz0123456789@github.com/o/r.git"
    r = U.make_reason(
        "step_failed",
        "fatal: could not read " + secret,
        "export API_KEY=sk-live-abcdef0123456789",
    )
    assert "ghp_" not in r["text"] and "sk-live" not in r["fix"]
    U.report("flight:f9", kind="flight", name="P", reason=r)
    (ev,) = _named(bus, "run.unattended_failed")
    assert "ghp_" not in ev["data"]["detail"]
    with open(U.store_path()) as fh:
        assert "ghp_" not in fh.read()


def test_the_phone_push_is_generic_with_agent_words_off(monkeypatch):
    from backend.web.addons import notify

    rule = next(r for r in notify.NOTIFY_RULES if r["id"] == "unattended_failed")
    item = {
        "key": "flight:f1",
        "kind": "flight",
        "name": "Weekly blog post",
        "by": "schedule",
        "reason": U.make_reason("step_failed", "Run the tests failed: printed secret"),
    }
    env = {
        "event": "run.unattended_failed",
        "session": "s",
        "data": dict(
            item,
            title=U.title_line(item),
            detail=U.detail_line(item),
            plain=U.plain_line(item),
        ),
    }
    monkeypatch.setattr(notify, "_agent_words_on", lambda: False)
    body, _ = notify.push_body(rule, env, None)
    assert body == "A step failed. Open MindFlock to see why"
    assert "printed" not in body
    monkeypatch.setattr(notify, "_agent_words_on", lambda: True)
    body, _ = notify.push_body(rule, env, None)
    assert "printed secret" in body


# --------------------------------------------------------------------------- #
# 3. Only a start nobody pressed is unattended
# --------------------------------------------------------------------------- #
def test_a_persons_intake_start_is_attended_and_the_pipelines_is_not():
    plan = _plan()
    person = F.arm_pending("tix-1", plan["id"], {"kind": "ticket", "id": "1"})
    assert person["by"] == "intake" and not U.is_unattended(person)
    _halt(person)
    assert U.on_flight(person, F.get(person["id"])) is None
    pipeline = F.arm_pending(
        "tix-2", plan["id"], {"kind": "ticket", "id": "2"}, auto=True
    )
    assert F.get(pipeline["id"])["auto"] is True and U.is_unattended(pipeline)
    assert U.on_flight(pipeline, _halt(pipeline)) is not None


def test_the_pipeline_marks_its_own_auto_starts():
    import inspect

    from backend.ticket_ingestion import session_runner

    src = inspect.getsource(session_runner)
    assert 'by="intake", branch=branch, auto=True' in src


# --------------------------------------------------------------------------- #
# 4. A dismissed item stays dismissed until its condition begins again
# --------------------------------------------------------------------------- #
def _signed_out_row(since):
    return {
        "title": "s",
        "program": "claude",
        "activity": "clarify",
        "activity_since": since,
        "asking": {"kind": "dialog", "text": "Select login method:"},
    }


def test_a_dismissed_signed_out_item_is_not_raised_again_every_minute(bus):
    f = F.take_off(_plan(), session="s", by="schedule")
    since = NOW - 600
    rows = {"s": _signed_out_row(since)}
    assert len(U.scan_flights(NOW, [f], rows)) == 1
    U.clear(U.flight_key(f), "dismissed", NOW + 1)
    for later in (NOW + 60, NOW + 120, NOW + 3600):
        assert U.scan_flights(later, [f], rows) == []
    assert len(_named(bus, "run.unattended_failed")) == 1
    # Logged in, then logged out again later: news again.
    rows = {"s": _signed_out_row(NOW + 4000)}
    assert len(U.scan_flights(NOW + 4100, [f], rows)) == 1


def test_a_dismissed_stall_stays_dismissed_until_the_route_moves_and_stalls_again():
    f = _aged(F.take_off(_plan(), session="s", by="schedule"), NOW - 4 * 3600)
    assert len(U.scan_flights(NOW, [f], {})) == 1
    U.clear(U.flight_key(f), "dismissed", NOW + 1)
    assert U.scan_flights(NOW + 60, [f], {}) == []
    assert U.scan_flights(NOW + 7200, [f], {}) == []
    moved = _aged(f, NOW + 100)
    assert len(U.scan_flights(NOW + 100 + 4 * 3600, [moved], {})) == 1


# --------------------------------------------------------------------------- #
# 5. One writer at a time across processes; last_alive out of the items file
# --------------------------------------------------------------------------- #
def test_a_write_waits_for_another_process_holding_the_store_lock():
    from backend import compat

    path = U.store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    compat.flock(fd, compat.LOCK_EX)
    done = threading.Event()

    def write():
        U.report("flight:f1", kind="flight", name="P", reason=_reason())
        done.set()

    t = threading.Thread(target=write)
    t.start()
    try:
        assert not done.wait(0.4)  # held by "another process"
        assert not os.path.exists(path)
    finally:
        os.close(fd)  # releases the flock
    t.join(5)
    assert done.is_set() and U.get("flight:f1") is not None


def test_a_quiet_tick_never_rewrites_the_items_file(monkeypatch):
    from backend.web.core import remote

    monkeypatch.setattr(U, "_snapshot", lambda: [])
    monkeypatch.setattr(U, "_pipeline_ledger", lambda: [])
    monkeypatch.setattr(remote, "fleet_devices", lambda: [])
    U.report("flight:f1", kind="flight", name="P", reason=_reason())
    before = os.stat(U.store_path()).st_mtime_ns
    asyncio.run(U.tick(NOW + 10))
    asyncio.run(U.tick(NOW + 70))
    assert os.stat(U.store_path()).st_mtime_ns == before
    assert U.load_alive()["last_alive"] == NOW + 10  # its own file
    assert "last_alive" not in U._load()["meta"]


# --------------------------------------------------------------------------- #
# 6. Stalled means not working, at a stop whose job is to work
# --------------------------------------------------------------------------- #
def test_no_stall_while_the_agent_works_or_asks():
    f = _aged(F.take_off(_plan(), session="s", by="schedule"), NOW - 5 * 3600)
    assert U.stall_reason(f, [], NOW) is not None
    assert U.stall_reason(f, [], NOW, {"activity": "working"}) is None
    assert (
        U.stall_reason(f, [], NOW, {"activity": "idle", "asking": {"kind": "dialog"}})
        is None
    )


def test_no_stall_at_a_stop_whose_job_is_to_wait():
    for kind in ("wait", "you", "reviews", "checks", "join", "verify", "ship"):
        plan = F.save_plan(
            {
                "name": "W",
                "steps": [{"kind": kind, "title": "Wait", "config": _config(kind)}],
            }
        )
        f = _aged(F.take_off(plan, session="w-" + kind, by="schedule"), NOW - 9 * 3600)
        assert U.stall_reason(f, [], NOW) is None, kind


def test_a_route_already_in_flight_at_first_boot_is_not_judged_until_it_moves():
    f = _aged(F.take_off(_plan(), session="s", by="schedule"), NOW - 9 * 3600)
    assert U.stall_reason(f, [], NOW, since_boot=NOW - 60) is None
    moved = _aged(f, NOW - 4 * 3600)
    assert U.stall_reason(moved, [], NOW, since_boot=NOW - 5 * 3600) is not None


def test_a_review_round_counts_as_movement():
    f = _aged(F.take_off(_plan(), session="s", by="schedule"), NOW - 9 * 3600)
    sid = f["steps"][0]["id"]
    f["step_states"][sid]["detail"]["phase_since"] = NOW - 60
    assert U.stall_reason(f, [], NOW) is None


# --------------------------------------------------------------------------- #
# 7. Nothing stays open forever
# --------------------------------------------------------------------------- #
def test_open_items_expire_quietly_after_a_week_and_tickets_after_a_day(bus):
    U.report("flight:old", kind="flight", name="P", reason=_reason(at=NOW - 8 * 86400))
    U.report(
        "ticket:sc-1", kind="ticket", name="sc-1", reason=_reason(at=NOW - 25 * 3600)
    )
    U.report("flight:new", kind="flight", name="P", reason=_reason(at=NOW))
    n = len(bus)
    U.report("flight:another", kind="flight", name="P", reason=_reason(at=NOW))
    assert U.get("flight:old")["cleared_why"] == "expired"
    assert U.get("ticket:sc-1")["cleared_why"] == "expired"
    assert U.get("flight:new")["state"] == "open"
    assert not _named(bus[n:], "run.unattended_cleared")  # no notification


def test_a_deleted_schedule_closes_its_missed_item():
    U.report(
        "missed:template:gone",
        kind="missed",
        name="Gone",
        reason=_reason(code="missed"),
    )
    U.scan_missed(
        NOW, schedules=[], here=True, prev_alive=NOW, boot_at=NOW - 86400, ticks=[]
    )
    assert U.get("missed:template:gone")["cleared_why"] == "gone"


def test_a_later_good_run_closes_an_earlier_refusal():
    U.report_template_failure("Docs sweep", "No folder at /x", NOW - 7200)
    key = "template:docs sweep:%d" % int(NOW - 7200)
    assert U.get(key)["state"] == "open"
    sched = [
        (
            "template",
            "docs sweep",
            "Docs sweep",
            {"at": "09:00", "days": "daily"},
            {"armed_at": NOW - 86400, "history": [{"at": NOW - 60, "session": "d"}]},
        )
    ]
    U.scan_missed(
        NOW, schedules=sched, here=True, prev_alive=NOW, boot_at=NOW - 86400, ticks=[]
    )
    assert U.get(key)["cleared_why"] == "ran"


def test_a_template_runs_item_goes_with_its_session():
    from backend.web.core import template_schedule as ts

    runs = {
        "nightly": {
            "last_trigger": "schedule",
            "last_run_at": NOW - 600,
            "last_session": "nightly-1",
        }
    }
    rows = {"nightly-1": _signed_out_row(NOW - 300)}
    rows["nightly-1"]["title"] = "nightly-1"
    assert len(U.scan_templates(NOW, rows, runs)) == 1
    U.scan_templates(NOW + 60, {"other": {"title": "other"}}, runs)
    key = "template:nightly:%d" % int(NOW - 600)
    assert U.get(key)["cleared_why"] == "gone"
    assert ts  # imported for its runs shape


# --------------------------------------------------------------------------- #
# 8. A device that was away gets ONE quiet summary; a run since clears
# --------------------------------------------------------------------------- #
HOURLY = {"cron": "0 * * * *"}


def test_a_missed_item_clears_once_the_schedule_runs_again():
    boot = NOW - 3 * 86400
    up = dict(prev_alive=boot, boot_at=boot, ticks=[boot + i * 60 for i in range(5000)])
    rec = {"armed_at": NOW - 2 * 86400, "history": []}
    sched = [("plan", "p_1", "Hourly", HOURLY, rec)]
    (item,) = U.scan_missed(NOW, schedules=sched, here=True, **up)
    rec2 = {"armed_at": rec["armed_at"], "history": [{"at": NOW + 30}]}
    later = [("plan", "p_1", "Hourly", HOURLY, rec2)]
    # The older due times of the last day still have no run, but it ran
    # after them: nothing is raised, and the item goes.
    assert U.scan_missed(NOW + 60, schedules=later, here=True, **up) == []
    assert U.get(item["key"])["state"] == "cleared"


def test_schedules_missed_while_this_device_was_off_are_one_quiet_item(bus):
    night, morning = NOW - 8 * 3600, NOW - 300
    # Both ran right up to the night; then this device was off till morning.
    rec = {"armed_at": NOW - 3 * 86400, "history": [{"at": night - 10}]}
    sched = [
        ("plan", "p_1", "Hourly sync", HOURLY, rec),
        ("template", "nightly", "Half past", {"cron": "30 * * * *"}, dict(rec)),
    ]
    raised = U.scan_missed(
        NOW, schedules=sched, here=True, prev_alive=night, boot_at=morning, ticks=[]
    )
    assert len(raised) == 1
    (item,) = raised
    assert item["key"].startswith("missed:away:")
    assert item["push"] is False and item["quiet"] is True
    assert item["action"] == {"kind": "schedule"}
    assert "MindFlock wasn't running" in item["reason"]["text"]
    assert U.title_line(item).endswith("didn't start")
    assert not [i for i in U.items() if i["key"].startswith("missed:plan:")]
    # Both ran since: it goes.
    ran = [
        (k, key, n, s, dict(r, history=[{"at": NOW + 10}])) for k, key, n, s, r in sched
    ]
    U.scan_missed(
        NOW + 60, schedules=ran, here=True, prev_alive=night, boot_at=morning, ticks=[]
    )
    assert U.get(item["key"])["state"] == "cleared"


def test_the_quiet_item_is_never_pushed_or_announced():
    from backend.web.addons import notify

    rule = next(r for r in notify.NOTIFY_RULES if r["id"] == "unattended_failed")
    assert notify._own_push(rule, {"quiet": True, "push": False}) is False
    assert notify._own_push(rule, {"quiet": True}) is False
    assert notify._own_push(rule, {"push": True}) is True


# --------------------------------------------------------------------------- #
# 9. Several sessionless items raised together each reach the phone
# --------------------------------------------------------------------------- #
def test_sessionless_items_raised_together_are_each_pushed(
    monkeypatch, isolate_settings_store
):
    from backend.config import settings as S
    from backend.web.addons import notify

    sent = []
    monkeypatch.setattr(notify.ntfy, "publish_soon", lambda cfg, **kw: sent.append(kw))
    S.update_settings(
        notifications={
            "ntfy_enabled": True,
            "ntfy_topic": "t1",
            "ntfy_server": "https://ntfy.example.test",
        }
    )
    addon = notify.NotifyAddon()
    for key in ("missed:plan:a", "missed:plan:b", "ticket:sc-2"):
        item = {
            "key": key,
            "kind": "missed",
            "name": key,
            "by": "schedule",
            "push": True,
            "reason": U.make_reason("missed", "Didn't start"),
        }
        addon._on_event(
            {
                "seq": 1,
                "event": "run.unattended_failed",
                "session": "",
                "old": None,
                "new": None,
                "ts": 0.0,
                "data": dict(
                    item, title=U.title_line(item), detail="Didn't start", plain="x"
                ),
            }
        )
    assert len(sent) == 3


# --------------------------------------------------------------------------- #
# 11. Cost: write only on change
# --------------------------------------------------------------------------- #
def test_a_still_failing_route_costs_no_write(monkeypatch):
    writes = []
    real = U.atomic_write_json
    monkeypatch.setattr(
        U, "atomic_write_json", lambda *a, **k: (writes.append(a[0]), real(*a, **k))
    )
    U.report("flight:f1", kind="flight", name="P", reason=_reason())
    n = len(writes)
    for _ in range(3):
        U.report("flight:f1", kind="flight", name="P", reason=_reason())
    assert len(writes) == n
    mutated = []
    monkeypatch.setattr(F, "mutate", lambda fid, fn: mutated.append(fid))
    U._note_failure({"id": "f1", "failure": _reason()}, _reason())
    assert mutated == []
    U._note_failure({"id": "f1", "failure": None}, _reason())
    assert mutated == ["f1"]


def test_one_items_read_does_not_copy_the_whole_store(monkeypatch):
    U.report("flight:f1", kind="flight", name="P", reason=_reason())
    monkeypatch.setattr(
        U, "_load", lambda: (_ for _ in ()).throw(AssertionError("copied"))
    )
    assert U.get("flight:f1")["key"] == "flight:f1"


# --------------------------------------------------------------------------- #
# 12. With the rule off, the older rules speak exactly as before
# --------------------------------------------------------------------------- #
def test_with_the_rule_off_nothing_is_marked_covered(monkeypatch, bus):
    from backend.web.addons import notify

    monkeypatch.setattr(notify, "rule_enabled", lambda rid: rid != "unattended_failed")
    f = F.take_off(_plan(), session="s", by="schedule")
    before = F.get(f["id"])
    D._announce(before, _halt(f))
    assert U.get(U.flight_key(f)) is not None  # the card is still there
    assert not [e for e in bus if (e.get("data") or {}).get("covered_by")]
    monkeypatch.setattr(notify, "rule_enabled", lambda rid: True)
    g = F.take_off(_plan(), session="t", by="schedule")
    D._announce(F.get(g["id"]), _halt(g))
    assert [e for e in bus if (e.get("data") or {}).get("covered_by")]


# --------------------------------------------------------------------------- #
# The reviewer's questions
# --------------------------------------------------------------------------- #
def test_deleting_a_session_closes_its_items():
    U.subscribe()
    U.report("flight:f1", kind="flight", name="P", reason=_reason(), session="s")
    events.BUS.emit("session.deleted", session="s")
    assert U.get("flight:f1")["cleared_why"] == "gone"


def test_a_turn_failure_from_before_the_stop_began_is_not_this_runs():
    row = {
        "title": "s",
        "program": "claude",
        "activity": "idle",
        "turn_failure": {"kind": "auth", "ts": NOW - 3600},
    }
    assert U.session_reason(row, "", NOW)["code"] == "signed_out"
    assert U.session_reason(row, "", NOW, not_before=NOW - 60) is None


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs time.tzset")
def test_the_watchdog_agrees_with_the_scheduler_across_dst(monkeypatch):
    """The watchdog asks the scheduler's own ``next_due`` (local time,
    ``isdst=-1``): a slot in the skipped hour (spring) or the repeated hour
    (autumn) is one epoch to both, so a run at it is never "missed"."""
    import datetime as dt

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        for day, at in (((2026, 3, 8), "02:30"), ((2026, 11, 1), "01:30")):
            start = time.mktime((*day, 0, 0, 0, 0, 0, -1)) - 86400
            end = start + 3 * 86400
            sched = {"at": at, "days": "daily"}
            dues = U.due_times(sched, start, end)
            assert dues == sorted(set(dues)) and len(dues) == 3
            rec = {"armed_at": start, "history": [{"at": d + 5} for d in dues]}
            assert U.missed_dues(sched, rec, end + 3600, window=4 * 86400) == []
        assert dt  # (the date module documents the days above)
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()


# --------------------------------------------------------------------------- #
# The principle: someone who sets nothing to start by itself sees no change
# --------------------------------------------------------------------------- #
def _strip(envs):
    return [
        (e["event"], e.get("session"), e.get("old"), e.get("new"), e.get("data"))
        for e in envs
    ]


def test_hand_started_routes_and_intake_raise_nothing_and_announce_as_before(
    monkeypatch, bus
):
    """No schedule, hook, watched branch or pipeline auto-start: a person's
    routes and Intake starts — halting, parking on a failure, sitting on a
    signed-out screen for hours, stalling — create no unattended item, and
    every event they announce is byte-for-byte what it was before this
    feature (``on_flight`` stubbed out = the code before it)."""
    plan = _plan()

    def fly(tag):
        out = [
            F.take_off(plan, session=tag + "-mine", by="user"),
            F.take_off(plan, session=tag + "-worker", by="agent:boss"),
            F.arm_pending(tag + "-tix", plan["id"], {"kind": "ticket", "id": tag}),
        ]
        return out

    def announce_all(fs):
        out = []
        for f in fs:
            before = F.get(f["id"])
            after = _halt(dict(before))
            n = len(bus)
            D._announce(before, after)
            for e in _strip(bus[n:]):
                # The same moves on fresh routes: only ids and titles differ.
                out.append(
                    repr(e)
                    .replace(f["id"], "<id>")
                    .replace(f["session"].split("-", 1)[0] + "-", "<tag>-")
                )
        return out

    with_feature = announce_all(fly("a"))
    with monkeypatch.context() as m:
        m.setattr(U, "on_flight", lambda before, after: None)
        without = announce_all(fly("b"))
    assert with_feature and with_feature == without
    flown = fly("c")
    rows = {
        f["session"]: dict(_signed_out_row(NOW - 9 * 3600), title=f["session"])
        for f in flown
    }
    aged = [_aged(F.get(f["id"]), NOW - 9 * 3600) for f in flown]
    assert U.scan_flights(NOW, aged, rows) == []
    assert U.items(include_cleared=True) == []
    assert not _named(bus, "run.unattended_failed")
