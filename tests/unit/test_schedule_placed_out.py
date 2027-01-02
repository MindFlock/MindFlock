"""A scheduled run placed on another computer holds back the next run here
exactly as a local one does (core.template_schedule ``flight_hold`` /
``run_hold``; docs/flights.md "Scheduled plans").

When this computer has no room, a scheduled route's session (and a scheduled
template's) may start on another of the person's computers
(core.placement_apply). Its ``last_session`` is then ``<device>::<name>`` and
there is no flight here, so the old check found nothing busy and started the
next run beside the one still going there. Pinned here, against the remote
rows mirror (``remote._DEVICES[...]["instances"]``, its cache: no network)
and the placement record (``placement_unsettled.json``):

* busy there (working / asking / at a limit, or its route in the air) → held,
  naming the computer;
* sent and not yet answered (sending / unknown) → held; settled back here →
  the local session and flight decide;
* gone there, or idle with its route finished → not held;
* that computer unreadable → held for :data:`PLACED_UNREAD_HOLD_S` from when
  the run started or was last seen busy (kept on disk: a restart counts on),
  then the next run starts and its history says why;
* a computer no longer linked never holds the schedule;
* a renamed session there is still the run's; a different, later session
  under the same name is not.

Clock injected, stores in tmp, the take-off and the create stubbed; no real
device, session or account is touched.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import time

import pytest

from backend.web import server
from backend.web.core import flight_driver as D
from backend.web.core import flight_triggers as FT
from backend.web.core import flights as F
from backend.web.core import placement_apply as A
from backend.web.core import remote as R
from backend.web.core import template_schedule as ts

DEV = "mac"
LABEL = "Mac mini"


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATE_RUNS_FILE", str(tmp_path / "tpl_runs.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(tmp_path / "tpl.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(tmp_path / "u.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_REQUESTS_FILE", str(tmp_path / "r.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(server.ENGINE, "instances", {})
    monkeypatch.setattr(ts, "_FIRE_LOCK", None)
    monkeypatch.setattr(ts, "automation_here", lambda: True)
    monkeypatch.setattr(ts, "automation_elsewhere", lambda: "")
    monkeypatch.setattr(ts, "_session_activity", lambda t: "")
    # The other computer: linked by a pasted token, its rows set per test.
    monkeypatch.setattr(R, "_DEVICES", {})
    monkeypatch.setattr(R, "_TOKENS", {DEV: "tok"})
    monkeypatch.setattr(server._events.BUS, "emit", lambda ev, **kw: None)
    from backend.web.addons import templates as _tpl_addon

    monkeypatch.setattr(_tpl_addon, "_agent_installed", lambda program: True)
    monkeypatch.setattr(_tpl_addon, "_github_connected", lambda: True)
    yield


def _at(day: int, hh: int, mm: int = 0, ss: int = 30) -> float:
    return time.mktime(dt.datetime(2026, 10, day, hh, mm, ss).timetuple())


def _device(rows, ok=True, reachable=True):
    """The mirror's cached state of the other computer (what the loop read)."""
    R._DEVICES[DEV] = {
        "key": DEV,
        "host": LABEL,
        "reachable": reachable,
        "remote_control": True,
        "auth": False,
        "instances_ok": ok,
        "instances": list(rows),
    }


def _row(title="hourly-1", activity="idle", flight_state=None, **kw):
    row = {"title": title, "activity": activity, **kw}
    if flight_state is not None:
        row["flight"] = {"id": "f_there", "state": flight_state, "plan_name": "Hourly"}
    return row


def _hourly() -> dict:
    return F.save_plan(
        {
            "name": "Hourly",
            "trigger": {"kind": "schedule", "schedule": {"cron": "0 * * * *"}},
            "session": {"repo_path": "/repo"},
            "steps": [{"kind": "agent", "config": {"prompt": "Tidy {subject}"}}],
        }
    )


CLOCK = {"now": 0.0}


def _placed_start(calls: list, name="hourly-1", rid="pl_1", state="there"):
    """A take-off whose session went to the other computer: the placement
    record kept (as placement_apply keeps it) and flight_driver's answer."""

    async def start(body):
        calls.append(body)
        plan = F.get_plan(body["plan_id"])
        A._unsettled_put(
            {
                "id": rid,
                "device": DEV,
                "label": LABEL,
                "name": name,
                "kind": "flight",
                "how": "held",
                "state": state,
                "since": CLOCK["now"],
                "settled_at": CLOCK["now"],
            }
        )
        return D._placed_elsewhere(
            plan, R.join_title(DEV, name), by=body["by"], subject=body["subject"]
        )

    return start


def _local_start(calls: list, session="hourly-2"):
    async def start(body):
        calls.append(body)
        plan = F.get_plan(body["plan_id"])
        return F.take_off(plan, session=session, subject=body["subject"], by=body["by"])

    return start


def _tick(now, start):
    CLOCK["now"] = now
    return asyncio.run(ts.tick_flights(now=now, here=True, start=start))


def _rec(p) -> dict:
    return ts.load_runs(ts.flight_runs_path())[p["id"]]


def _placed_run(calls=None, **kw):
    """An hourly plan whose 09:00 run went to the other computer."""
    p = _hourly()
    calls = [] if calls is None else calls
    start = _placed_start(calls, **kw)
    assert _tick(_at(29, 8, 30), start) == []  # arms it
    assert _tick(_at(29, 9), start) == [p["id"]]
    return p, calls


# --------------------------------------------------------------------------- #
# The run's record
# --------------------------------------------------------------------------- #
def test_a_placed_run_keeps_where_it_went_and_is_not_called_failed():
    p, _calls = _placed_run()
    rec = _rec(p)
    assert rec["last_session"] == "mac::hourly-1"
    assert rec["last_flight"] == ""
    assert rec["last_place_id"] == "pl_1"
    assert not rec.get("last_error")
    row = ts.flight_plans_status([p], now=_at(29, 9, 5))[0]["runs"]
    assert row["last_session"] == "mac::hourly-1"
    assert row["health"]["state"] not in ("failed", "did_not_start")
    assert not row["history"][0].get("error")


# --------------------------------------------------------------------------- #
# Busy there / finished there / gone
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "activity,words",
    [
        ("working", "still working"),
        ("clarify", "waiting on a question"),
        ("limit", "usage limit"),
        # Listed there before its agent was read (server.UNREAD_ACTIVITY):
        # a run placed a moment ago, not a free computer.
        ("starting", "still starting"),
    ],
)
def test_its_session_busy_there_holds_the_next_run(activity, words):
    p, calls = _placed_run()
    _device([_row(activity=activity)])
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    rec = _rec(p)
    assert words in rec["last_skip"] and LABEL in rec["last_skip"]
    assert rec["history"][0]["skipped"] == rec["last_skip"]
    assert rec["placed_seen_at"] == _at(29, 10)  # kept: a restart counts on
    assert len(calls) == 1


def test_its_route_still_in_the_air_there_holds_the_next_run():
    p, calls = _placed_run()
    _device([_row(activity="idle", flight_state="waiting_you")])
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert _rec(p)["last_skip"] == "the previous flight is still in the air on Mac mini"


def test_idle_with_its_route_finished_there_lets_the_next_run_go():
    p, calls = _placed_run()
    _device([_row(activity="idle", flight_state="done")])
    assert _tick(_at(29, 10), _local_start(calls)) == [p["id"]]
    assert _rec(p)["last_session"] == "hourly-2"


def test_gone_there_lets_the_next_run_go():
    p, calls = _placed_run()
    _device([_row(title="something-else", activity="working")])
    assert _tick(_at(29, 10), _local_start(calls)) == [p["id"]]


def test_a_run_just_placed_and_not_yet_listed_there_is_not_gone():
    _placed_run()
    _device([])
    rec = _rec_of_first()
    # A trigger a minute after the start: the list as read here may lag it.
    assert "not in its list yet" in ts.flight_busy_reason(rec, now=_at(29, 9, 1))
    assert ts.flight_busy_reason(rec, now=_at(29, 9, 10)) == ""


def _rec_of_first() -> dict:
    runs = ts.load_runs(ts.flight_runs_path())
    return next(r for r in runs.values() if r.get("last_session") == "mac::hourly-1")


# --------------------------------------------------------------------------- #
# Not yet answered / settled here
# --------------------------------------------------------------------------- #
def test_unknown_holds_then_settled_there_is_read_there():
    p, calls = _placed_run(state="unknown")
    _device([])  # it never listed it: still not "gone" while unanswered
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert "has not said yet whether it started it" in _rec(p)["last_skip"]
    # It answers: started there, under another name (the record keeps its id).
    A._unsettled_update(
        "pl_1", state="there", name="hourly-1-2", settled_at=_at(29, 10)
    )
    _device([_row(title="hourly-1-2", activity="working")])
    assert _tick(_at(29, 11), _placed_start(calls)) == []
    assert _rec(p)["last_skip"] == "the previous run is still working on Mac mini"
    _device([_row(title="hourly-1-2", activity="idle")])
    assert _tick(_at(29, 12), _local_start(calls)) == [p["id"]]


def test_unknown_then_settled_here_reads_the_local_session_and_flight():
    p, calls = _placed_run(state="unknown")
    # Settled here: its route was armed on the local session.
    plan = F.get_plan(p["id"])
    local = F.take_off(plan, session="hourly-1-here", subject={}, by="schedule")
    A._unsettled_update(
        "pl_1",
        state="here",
        started=True,
        status=202,
        local_title="hourly-1-here",
        settled_at=_at(29, 9, 5),
    )
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert _rec(p)["last_skip"] == "the previous flight is still in the air"
    F.mutate(local["id"], lambda x: x.update(state="done"))
    assert _tick(_at(29, 11), _local_start(calls)) == [p["id"]]


def test_settled_here_but_it_failed_here_does_not_hold():
    p, calls = _placed_run(state="unknown")
    A._unsettled_update(
        "pl_1", state="here", started=True, status=500, local_title="", error="boom"
    )
    assert _tick(_at(29, 10), _local_start(calls)) == [p["id"]]


# --------------------------------------------------------------------------- #
# Unreadable: what was last known, bounded
# --------------------------------------------------------------------------- #
def test_unreachable_holds_within_the_bound_then_goes_ahead_and_says_why():
    p, calls = _placed_run()
    started = _at(29, 9)
    _device([_row(activity="working")], reachable=False)
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert "can't be read right now" in _rec(p)["last_skip"]
    assert LABEL in _rec(p)["last_skip"]
    assert started + ts.PLACED_UNREAD_HOLD_S > _at(29, 14)
    assert _tick(_at(29, 14), _placed_start(calls)) == []
    # Past the bound (counted from the start: it was never seen busy).
    assert started + ts.PLACED_UNREAD_HOLD_S < _at(29, 16)
    assert _tick(_at(29, 16), _local_start(calls)) == [p["id"]]
    entry = _rec(p)["history"][0]
    assert entry["session"] == "hourly-2"
    assert entry["note"] == (
        "Started after waiting 7 hours: Mac mini could not be read, and the "
        "previous run may still be running there"
    )


def test_after_the_bound_the_note_says_what_was_not_known():
    p, calls = _placed_run(state="unknown")
    assert _tick(_at(29, 16), _local_start(calls)) == [p["id"]]
    assert _rec(p)["history"][0]["note"] == (
        "Started after waiting 7 hours: Mac mini never said whether it started "
        "the previous run, and it may be running there"
    )


def test_after_the_bound_a_start_that_came_back_here_is_not_blamed_on_the_other():
    p, calls = _placed_run(state="unknown")
    A._unsettled_update("pl_1", state="here", started=False)
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert _tick(_at(29, 16), _local_start(calls)) == [p["id"]]
    assert _rec(p)["history"][0]["note"] == (
        "Started after waiting 7 hours: the previous run was to start on this "
        "computer and never did"
    )


@pytest.mark.parametrize("bad", ["abc", [1], {}])
def test_a_damaged_run_record_never_raises(bad):
    """tick claims every due slot first: a raise here lost the others."""
    _placed_run(state="unknown")
    title = LABEL and "mini::hourly-1"
    for rec in (
        {"last_session": title, "last_run_at": bad, "placed_seen_at": bad},
        {"last_session": title, "last_place_id": "pl_1", "last_run_at": bad},
    ):
        for state in ("unknown", "there", "here"):
            A._unsettled_update(
                "pl_1", state=state, started=True, status=bad, settled_at=bad
            )
            busy, note = ts.flight_hold(rec, _at(29, 10))
            assert isinstance(busy, str) and isinstance(note, str)


def test_its_list_unreadable_is_the_same_as_unreachable():
    p, calls = _placed_run()
    _device([_row(activity="idle")], ok=False)  # an error page: list not current
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert "can't be read right now" in _rec(p)["last_skip"]


def test_a_restart_counts_on_from_when_it_was_last_seen_busy():
    p, calls = _placed_run()
    _device([_row(activity="working")])
    assert _tick(_at(29, 13), _placed_start(calls)) == []  # seen busy at 13:00
    # This server restarts: the mirror is empty until the first sweep.
    R._DEVICES.clear()
    # 9 hours after the start, 3 after it was last seen busy: still held.
    assert _tick(_at(29, 18), _placed_start(calls)) == []
    assert "can't be read right now" in _rec(p)["last_skip"]
    assert _rec(p)["placed_seen_at"] == _at(29, 13)
    # Six hours after it was last seen busy: the next run starts.
    assert _tick(_at(29, 20), _local_start(calls)) == [p["id"]]
    assert "Mac mini" in _rec(p)["history"][0]["note"]


def test_a_computer_no_longer_linked_does_not_hold():
    p, calls = _placed_run()
    R._TOKENS.clear()  # not paired, not a fleet member
    _device([_row(activity="working")], reachable=False)
    assert _tick(_at(29, 10), _local_start(calls)) == [p["id"]]
    assert "no longer one of your linked computers" in _rec(p)["history"][0]["note"]


# --------------------------------------------------------------------------- #
# Which session there is the run's
# --------------------------------------------------------------------------- #
def test_a_rename_there_is_still_the_run():
    p, calls = _placed_run()
    _device([_row(activity="working", lineage_id="L1")])
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert _rec(p)["placed_lineage"] == "L1"
    _device([_row(title="renamed", activity="working", lineage_id="L1")])
    assert _tick(_at(29, 11), _placed_start(calls)) == []
    assert "still working on Mac mini" in _rec(p)["last_skip"]


def test_a_different_session_under_the_same_name_is_not_the_run():
    p, calls = _placed_run()
    # Seen once (busy), then closed there; a new session took its name.
    _device([_row(activity="working", lineage_id="L1")])
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    _device([_row(activity="working", lineage_id="L2")])
    assert _tick(_at(29, 11), _local_start(calls)) == [p["id"]]


def test_a_later_session_under_the_same_name_never_seen_before_is_not_the_run():
    p, calls = _placed_run()
    # Made there hours after the run started there: not the run's session.
    _device([_row(activity="working", created_at=_at(29, 9) + 3 * 3600)])
    assert _tick(_at(29, 13), _local_start(calls)) == [p["id"]]


def test_an_older_session_under_the_same_name_is_not_the_run():
    p, calls = _placed_run()
    _device([_row(activity="working", created_at=_at(28, 9))])
    assert _tick(_at(29, 10), _local_start(calls)) == [p["id"]]


# --------------------------------------------------------------------------- #
# The triggers share the check; a template's schedule too
# --------------------------------------------------------------------------- #
def test_a_trigger_holds_while_the_placed_run_is_busy_there():
    p, _calls = _placed_run()
    _device([_row(activity="working")])
    assert FT._held(F.get_plan(p["id"])) == (
        "the previous run is still working on Mac mini"
    )
    _device([_row(activity="idle", flight_state="done")])
    assert FT._held(F.get_plan(p["id"])) == ""


def _tpl_create(name="nightly-oct29"):
    made = []

    async def create(payload):
        made.append(payload)
        title = R.join_title(DEV, payload["title"])
        A._unsettled_put(
            {
                "id": "pl_t",
                "device": DEV,
                "label": LABEL,
                "name": payload["title"],
                "state": "there",
                "since": CLOCK["now"],
                "settled_at": CLOCK["now"],
            }
        )
        return 202, {"title": title, "placed": True}

    return made, create


def test_a_template_run_placed_elsewhere_holds_its_next_run(monkeypatch):
    from backend.web.addons import templates

    templates.save_template(
        {
            "name": "nightly",
            "repo_path": "/repo",
            "prompt": "do it",
            "schedule": {"cron": "0 * * * *"},
        }
    )
    made, create = _tpl_create()
    monkeypatch.setattr(ts, "_default_create", create)
    monkeypatch.setattr(ts, "_title_taken", lambda t: False)
    monkeypatch.setattr(ts, "_branch_taken", lambda tpl, t: False)
    CLOCK["now"] = _at(29, 8, 30)
    assert asyncio.run(ts.tick(now=_at(29, 8, 30), here=True)) == []
    CLOCK["now"] = _at(29, 9)
    assert asyncio.run(ts.tick(now=_at(29, 9), here=True)) == ["nightly"]
    rec = ts.load_runs()["nightly"]
    assert rec["last_session"].startswith("mac::") and rec["last_place_id"] == "pl_t"
    name = rec["last_session"].partition("::")[2]
    _device([_row(title=name, activity="clarify")])
    assert asyncio.run(ts.tick(now=_at(29, 10), here=True)) == []
    rec = ts.load_runs()["nightly"]
    assert rec["last_skip"] == "the previous run is waiting on a question on Mac mini"
    _device([_row(title=name, activity="idle")])
    assert asyncio.run(ts.tick(now=_at(29, 11), here=True)) == ["nightly"]
    assert len(made) == 2


def test_an_older_start_kept_under_the_same_name_is_not_this_run():
    # Last week's start there under the same name is still kept, settled.
    A._unsettled_put(
        {
            "id": "pl_old",
            "device": DEV,
            "label": LABEL,
            "name": "hourly-1",
            "state": "there",
            "since": _at(22, 9),
            "settled_at": _at(22, 9),
        }
    )
    p, calls = _placed_run(state="unknown")
    assert _rec(p)["last_place_id"] == "pl_1"
    _device([])
    assert _tick(_at(29, 10), _placed_start(calls)) == []
    assert "has not said yet" in _rec(p)["last_skip"]


# --------------------------------------------------------------------------- #
# What the schedule's row says of it (core.unattended.health)
# --------------------------------------------------------------------------- #
def _says(p):
    from backend.web.core import unattended as U

    sched = ts.schedule_or_none(p["trigger"]["schedule"])
    h = U.health("plan", p["id"], sched, _rec(p), _at(29, 9, 30))
    return h["state"], h["text"]


@pytest.mark.parametrize(
    "row, said",
    [
        (dict(flight_state="running"), ("running", "Running on Mac mini")),
        (dict(activity="working"), ("running", "Running on Mac mini")),
        (
            dict(flight_state="waiting_you"),
            ("running", "Waiting for you on Mac mini"),
        ),
        (dict(flight_state="done"), ("succeeded", "Succeeded")),
        (
            dict(flight={"state": "halted", "reason": "the check failed"}),
            ("failed", "Failed: the check failed"),
        ),
        (dict(flight_state="cancelled"), ("stopped", "Stopped before the end")),
        (dict(), ("succeeded", "Ran")),
    ],
)
def test_the_row_says_how_the_run_there_goes(row, said):
    p, _calls = _placed_run()
    _device([_row(**row)])
    assert _says(p) == said


def test_the_row_never_calls_a_run_it_cannot_see_done():
    p, _calls = _placed_run()
    _device([_row(flight_state="running")], reachable=False)
    assert _says(p) == ("unknown", "Started on Mac mini, which can't be read right now")
    _device([])
    assert _says(p) == ("succeeded", "Ran")  # closed there since


def test_the_row_of_a_start_not_answered_yet_and_of_one_settled_here():
    p, _calls = _placed_run(state="unknown")
    assert _says(p) == (
        "unknown",
        "Sent to Mac mini, which has not said yet whether it started",
    )
    F.take_off(F.get_plan(p["id"]), session="hourly-1-here", subject={}, by="schedule")
    A._unsettled_update(
        "pl_1", state="here", started=True, status=202, local_title="hourly-1-here"
    )
    assert _says(p) == ("running", "Running")
    A._unsettled_update("pl_1", status=500, local_title="")
    assert _says(p)[0] == "did_not_start"
