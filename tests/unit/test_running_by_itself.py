"""Routes › Running by itself (SPEC §7.2, OD-90, OD-100; T-184): every
unattended thing on one list (core.unattended "Running by itself"), the one
thing that stops each, Start again, and Stop all. Temp stores and fakes only:
no real session is paused, no real schedule touched."""

from __future__ import annotations

import asyncio
import time

import pytest

from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core import unattended as U

NOW = time.time()

SHIP_IT = [
    {"kind": "agent", "title": "Agent works"},
    {"kind": "command", "title": "Run the tests", "config": {"command": "true"}},
    {"kind": "ship", "title": "Push", "config": {"lane": "push"}},
    {"kind": "you", "title": "Approve", "config": {"text": "ok?"}},
]


@pytest.fixture(autouse=True)
def _stores(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv(
        "MINDFLOCK_UNATTENDED_STOPPED_FILE", str(tmp_path / "unattended_stopped.json")
    )
    monkeypatch.setattr(U, "this_device", lambda: "laptop")
    yield


@pytest.fixture
def templates(monkeypatch):
    """The template store, in memory."""
    from backend.web.addons import templates as T

    items = [
        {
            "name": "Nightly deps",
            "task": "bump",
            "schedule": {"at": "03:00", "days": "daily"},
        },
        {"name": "No schedule", "task": "x"},
    ]
    monkeypatch.setattr(T, "list_templates", lambda: [dict(t) for t in items])

    def save(tpl):
        for i, t in enumerate(items):
            if t["name"].lower() == tpl["name"].lower():
                items[i] = dict(tpl)
        return tpl

    monkeypatch.setattr(T, "save_template", save)
    return items


@pytest.fixture
def switches(monkeypatch):
    """The ticket pipeline's Auto-start and the Ideas switch, in memory."""
    state = {"intake": True, "ideas": False}
    monkeypatch.setattr(U, "_intake_on", lambda: state["intake"])
    monkeypatch.setattr(U, "_ideas_on", lambda: state["ideas"])

    async def set_intake(on):
        state["intake"] = on

    monkeypatch.setattr(U, "_set_intake", set_intake)
    monkeypatch.setattr(U, "_set_ideas", lambda on: state.update(ideas=on))
    return state


def _flight(session, plan, at=1, state="running"):
    f = F.take_off(plan, session=session, repo_root="/r", branch=session, attach=True)

    def fn(x):
        for s in x["steps"][:at]:
            x["step_states"][s["id"]]["state"] = "done"
        x["step_states"][x["steps"][at]["id"]].update(state="running")
        x["cursor"] = at
        x["state"] = state

    return F.mutate(f["id"], fn)


def _plan_id(name):
    return next(p["id"] for p in F.list_plans() if p["name"] == name)


def _sess(title, activity="idle", **kw):
    return dict({"title": title, "program": "claude", "activity": activity}, **kw)


def _fleet(templates, switches):
    """4 sessions on routes (3 flights + 1 lane), 2 agents working with no
    route, 2 schedules (a template, a saved route), the ticket pipeline's
    Auto-start, 1 stale reviewer — and things that are NOT running by
    themselves (an idle session, a template with no schedule)."""
    ship = F.save_plan({"name": "Ship it", "steps": [dict(s) for s in SHIP_IT]})
    F.save_plan(
        {
            "name": "Nightly audit",
            "steps": [{"kind": "agent", "title": "Audit"}],
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "02:00", "days": "daily"},
            },
        }
    )
    review = F.save_plan(
        {
            "name": "Second opinion",
            "steps": [
                {"kind": "agent", "title": "Agent works"},
                {"kind": "review", "title": "Second opinion"},
            ],
        }
    )
    for t in ("api-auth", "billing", "search-index"):
        _flight(t, ship)
    done = _flight("old-work", review, at=1)

    def finish(x):
        x["step_states"]["s2"].update(
            state="done", detail={"children": ["old-work-review"]}
        )
        x["state"] = "done"
        x["finished"] = NOW - 41 * 60

    F.mutate(done["id"], finish)
    sessions = [
        _sess("api-auth", "working"),
        _sess("billing"),
        _sess("search-index"),
        _sess("docs-fix", lane={"target": "pr", "owner": "docs-fix"}),
        _sess("worker-1", "working"),
        _sess("worker-2", "working", purpose="Rename the flags"),
        _sess("old-work"),
        _sess("old-work-review", "idle", parent="old-work"),
        _sess("idle-one"),
    ]
    return sessions


def test_ten_things_running_by_themselves_are_ten_rows(templates, switches):
    sessions = _fleet(templates, switches)
    rows = U.running_rows(NOW, sessions=sessions)
    by_group = {g: [r["id"] for r in rows if r["group"] == g] for g in U.RUN_GROUPS}
    assert by_group == {
        "route": [
            "route:api-auth",
            "route:billing",
            "route:search-index",
            "route:docs-fix",
        ],
        "working": ["agent:worker-1", "agent:worker-2"],
        "starts": [
            "template:nightly deps",
            "plan:%s" % _plan_id("Nightly audit"),
            "intake",
        ],
        "helpers": ["helper:old-work-review"],
    }
    assert len(rows) == 10
    assert U.count_running(rows) == 10
    parts = U.stop_all_parts(rows)
    assert parts == {
        "route": 4,
        "working": 2,
        "schedules": 2,
        "sources": 1,
        "helpers": 1,
        "total": 10,
    }
    # Short lines, one per kind (newcomer judge 4, finding 5).
    assert U.stop_all_lines(parts) == [
        "4 routes stop where they are. An agent at work on one pauses at the end of its turn.",
        "2 agents working with no route stop when their turns end.",
        "2 schedules and 1 source stop starting work.",
        "1 helper closes.",
    ]
    assert U.stop_all_line(parts) == " ".join(U.stop_all_lines(parts))
    assert U.stop_all_lines({"working": 1, "total": 1}) == [
        "1 agent working with no route stops when its turn ends."
    ]
    # Each row says the button that stops it; a route's is End route, never
    # a card's "Stop" (SPEC §7.2; judge 8, a working day, finding 2).
    assert {r["group"]: r["stop"] for r in rows} == {
        "route": "End route",
        "working": "Pause",
        "starts": "Stop",
        "helpers": "Close",
    }


def test_a_route_row_says_what_happens_next_and_amber_when_it_sends_work_out(
    templates, switches
):
    sessions = _fleet(templates, switches)
    rows = {r["id"]: r for r in U.running_rows(NOW, sessions=sessions)}
    api = rows["route:api-auth"]
    assert api["name"] == "Ship it"
    assert api["what"] == "Step 2 of 4 · Run the tests"
    assert api["next"] == "then push, by itself" and api["sends_out"] is True
    lane = rows["route:docs-fix"]
    assert lane["name"] == "Open a PR" and lane["sends_out"] is True
    helper = rows["helper:old-work-review"]
    assert (
        helper["why"] == "Its route finished 41 min ago; this reviewer never reported"
    )
    assert helper["can_start"] is False


def test_route_next_words():
    f = {
        "state": "running",
        "cursor": 0,
        "steps": [
            {"id": "s1", "kind": "agent", "title": "Agent works"},
            {"id": "s2", "kind": "review", "title": "Second opinion"},
            {
                "id": "s3",
                "kind": "ship",
                "title": "Open a PR",
                "config": {"lane": "pr", "ask_first": True},
            },
        ],
        "step_states": {},
    }
    assert U.route_next(f) == ("then second opinion", False)
    f["cursor"] = 1
    # Asks first: not "by itself".
    assert U.route_next(f) == ("then open a PR", False)
    assert U.route_next(dict(f, state="waiting_you")) == ("waits for you", False)
    assert (
        U.route_next(dict(f, state="ready", start_on="run"))[0]
        == "waits for you to press Run"
    )
    assert U.step_sends_out({"kind": "ship", "config": {}}) is True  # no lane = push
    assert U.step_sends_out({"kind": "ship", "config": {"lane": "commit"}}) is False
    # A halt point pauses the route before the stop: never "by itself".
    assert (
        U.step_sends_out({"kind": "ship", "config": {"lane": "push"}, "halt": True})
        is False
    )
    f["cursor"] = 0
    f["steps"][1] = dict(f["steps"][1], kind="ship", config={"lane": "push"}, halt=True)
    assert U.route_next(f) == ("then second opinion", False)


def _measured(**kw):
    rec = {
        "duration_s": 600.0,
        "tokens": {"total": 41000},
        "session_pct": None,
        "shared": False,
    }
    rec.update(kw)
    return rec


def test_run_cost_says_only_what_was_measured():
    # Nothing measured: nothing said.
    assert U.run_cost([]) == ""
    assert U.run_cost([_measured(tokens={"total": 0})]) == ""
    # The percent of the 5-hour window, averaged over the job's own runs.
    assert (
        U.run_cost([_measured(session_pct=2.0), _measured(session_pct=4.0)])
        == "about 3% of a 5-hour window per run"
    )
    assert (
        U.run_cost([_measured(session_pct=2.44)])
        == "about 2.4% of a 5-hour window per run"
    )
    assert (
        U.run_cost([_measured(session_pct=0.02)])
        == "under 0.1% of a 5-hour window per run"
    )
    assert (
        U.run_cost([_measured(session_pct=12.6)])
        == "about 13% of a 5-hour window per run"
    )
    # A run that shared the limit with other sessions holds their work too:
    # left out of the percent.
    assert (
        U.run_cost(
            [_measured(session_pct=40.0, shared=True), _measured(session_pct=2.0)]
        )
        == "about 2% of a 5-hour window per run"
    )
    # Another agent (no window meter): its tokens.
    assert U.run_cost([_measured()]) == "about 41k tokens per run"
    assert (
        U.run_cost([_measured(tokens={"total": 1_250_000})])
        == "about 1.2M tokens per run"
    )
    # Only shared runs: no honest percent, so the tokens it really spent.
    assert (
        U.run_cost([_measured(session_pct=40.0, shared=True)])
        == "about 41k tokens per run"
    )


def test_a_schedule_row_says_what_a_run_costs_and_nothing_when_unknown(
    templates, switches, tmp_path, monkeypatch
):
    import json

    from backend.web.core import job_usage

    store = tmp_path / "job_usage.json"
    monkeypatch.setenv("MINDFLOCK_JOB_USAGE_FILE", str(store))
    sessions = _fleet(templates, switches)
    audit = _plan_id("Nightly audit")
    rows = {r["id"]: r for r in U.running_rows(NOW, sessions=sessions)}
    # No run measured yet: no cost on any row, not a guess.
    assert {r["cost"] for r in rows.values()} == {""}
    store.write_text(
        json.dumps(
            {
                "open": [],
                "jobs": {
                    job_usage.job_id("template", "Nightly deps"): {
                        "kind": "template",
                        "key": "nightly deps",
                        "name": "Nightly deps",
                        "runs": [_measured(session_pct=3.0)],
                    },
                    job_usage.job_id("route", audit): {
                        "kind": "route",
                        "key": audit,
                        "name": "Nightly audit",
                        "runs": [_measured(tokens={"total": 8000})],
                    },
                },
            }
        )
    )
    rows = {r["id"]: r for r in U.running_rows(NOW, sessions=sessions)}
    assert rows["template:nightly deps"]["cost"] == (
        "about 3% of a 5-hour window per run"
    )
    assert rows["plan:%s" % audit]["cost"] == "about 8k tokens per run"
    # The ticket pipeline is not a job: nothing measured, nothing said.
    assert rows["intake"]["cost"] == ""


def test_stop_on_a_schedule_keeps_its_settings_and_start_again_turns_it_back_on(
    templates, switches
):
    before = dict(templates[0]["schedule"])
    out = asyncio.run(U.stop_row("template:nightly deps", NOW))
    assert out["row"]["state"] == U.STOPPED
    # Paused the way its own Pause does: when and what it runs are unchanged.
    sched = templates[0]["schedule"]
    assert sched.pop("paused") is True and sched == before
    templates[0]["schedule"]["paused"] = True
    # The template scheduler skips a paused schedule at its next time.
    from backend.web.core import template_schedule as ts

    assert "paused" in ts.normalize_schedule(templates[0]["schedule"])
    row = next(
        r
        for r in U.running_rows(NOW, sessions=[])
        if r["id"] == "template:nightly deps"
    )
    assert row["state"] == U.STOPPED and row["can_start"] is True
    asyncio.run(U.start_row("template:nightly deps"))
    assert templates[0]["schedule"] == before


def test_stop_on_a_saved_routes_schedule_pauses_its_trigger(templates, switches):
    plan = F.save_plan(
        {
            "name": "Nightly audit",
            "steps": [{"kind": "agent", "title": "Audit"}],
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "02:00", "days": "daily"},
            },
        }
    )
    rid = "plan:%s" % plan["id"]
    asyncio.run(U.stop_row(rid, NOW))
    trig = F.get_plan(plan["id"])["trigger"]
    assert trig["paused"] is True and trig["schedule"] == plan["trigger"]["schedule"]
    asyncio.run(U.start_row(rid))
    assert F.get_plan(plan["id"])["trigger"]["paused"] is False


def test_ideas_and_the_ticket_pipeline_stay_on_the_page_once_stopped(
    templates, switches
):
    switches["ideas"] = True
    ids = [r["id"] for r in U.running_rows(NOW, sessions=[])]
    assert "ideas" in ids and "intake" in ids
    asyncio.run(U.stop_row("ideas", NOW))
    asyncio.run(U.stop_row("intake", NOW))
    assert switches == {"intake": False, "ideas": False}
    rows = {r["id"]: r for r in U.running_rows(NOW, sessions=[])}
    assert rows["ideas"]["state"] == rows["intake"]["state"] == U.STOPPED
    asyncio.run(U.start_row("ideas"))
    assert switches["ideas"] is True


def test_end_route_keeps_the_session_and_start_again_puts_it_back_at_the_same_stop(
    templates, switches, monkeypatch
):
    ship = F.save_plan({"name": "Ship it", "steps": [dict(s) for s in SHIP_IT]})
    f = _flight("api-auth", ship, at=1)
    sessions = [_sess("api-auth")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    flown = []

    async def again(fid, body):
        flown.append((fid, body))
        return {"flight": None}

    monkeypatch.setattr(D, "again", again)
    monkeypatch.setattr(
        D,
        "operate",
        lambda fid, op: F.mutate(fid, lambda x: x.update(state="cancelled")),
    )
    out = asyncio.run(U.stop_row("route:api-auth", NOW))
    assert out["undo"] is True and out["row"]["state"] == U.STOPPED
    assert F.get(f["id"])["state"] == "cancelled"
    row = next(
        r for r in U.running_rows(NOW, sessions=sessions) if r["id"] == "route:api-auth"
    )
    assert (
        row["state"] == U.STOPPED
        and row["what"] == "Taken off its route at Run the tests"
    )
    asyncio.run(U.start_row("route:api-auth"))
    # Flown again on the same session at the first stop it had not finished.
    assert flown == [(f["id"], {"title": "api-auth", "at": F.RESUME})]
    assert "route:api-auth" not in U.load_stops()


def test_undo_puts_it_back_at_the_same_stop_once_and_starts_nothing_twice(
    templates, switches, monkeypatch
):
    """End route, then Undo (the toast's, within 10 s): the session is back on
    its route at the stop it was on. Undo pressed twice, in a row or at the
    same moment, flies the route once; the second is refused, so nothing
    starts twice (an Agent stop's sent prompt is never typed again either:
    test_flights_resume.test_fix5_again_never_types_a_sent_prompt_twice)."""
    ship = F.save_plan({"name": "Ship it", "steps": [dict(s) for s in SHIP_IT]})
    f = _flight("api-auth", ship, at=1)
    sessions = [_sess("api-auth")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    flown = []

    async def again(fid, body):
        await asyncio.sleep(0.01)  # a real take-off awaits; let a twin run in
        flown.append((fid, body))
        return {"flight": None}

    monkeypatch.setattr(D, "again", again)
    monkeypatch.setattr(
        D,
        "operate",
        lambda fid, op: F.mutate(fid, lambda x: x.update(state="cancelled")),
    )
    row = next(
        r for r in U.running_rows(NOW, sessions=sessions) if r["id"] == "route:api-auth"
    )
    assert row["stop"] == "End route"
    out = asyncio.run(U.stop_row("route:api-auth", NOW))
    assert out["undo"] is True

    async def two_undos():
        return await asyncio.gather(
            U.start_row("route:api-auth"),
            U.start_row("route:api-auth"),
            return_exceptions=True,
        )

    first, second = asyncio.run(two_undos())
    # Back on the same route, at the first stop it had not finished, once.
    assert flown == [(f["id"], {"title": "api-auth", "at": F.RESUME})]
    assert isinstance(first, dict)
    assert isinstance(second, U.RunError) and second.error == "not_stopped"
    # A third press later is refused the same way and flies nothing.
    with pytest.raises(U.RunError) as err:
        asyncio.run(U.start_row("route:api-auth"))
    assert err.value.error == "not_stopped"
    assert len(flown) == 1
    assert "route:api-auth" not in U.load_stops()


def test_pause_waits_for_the_end_of_the_turn(templates, switches, monkeypatch):
    sessions = [_sess("worker-1", "working")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    paused = []

    async def pause(title):
        paused.append(title)
        return True

    monkeypatch.setattr(U, "_pause_now", pause)
    asyncio.run(U.stop_row("agent:worker-1", NOW))
    assert paused == []  # still on its turn
    row = next(
        r for r in U.running_rows(NOW, sessions=sessions) if r["id"] == "agent:worker-1"
    )
    # Still in its turn: said as it is, and still counted (newcomer judge 10, 3).
    assert row["state"] == U.STOPPED and row["finishing"] is True
    assert row["what"] == "Stops when its turn ends (it is still working)"
    assert asyncio.run(U.settle_pauses(NOW)) == []
    sessions[0]["activity"] = "idle"  # the turn ended
    assert asyncio.run(U.settle_pauses(NOW)) == ["worker-1"]
    assert paused == ["worker-1"]
    row = next(
        r for r in U.running_rows(NOW, sessions=sessions) if r["id"] == "agent:worker-1"
    )
    assert row["what"] == "Paused: its work stays"


def test_a_marked_pause_needs_no_signal_and_leaves_a_working_agent_alone(
    templates, switches, monkeypatch
):
    """A turn that ends with no ``session.turn_ended``: the watch sees it and
    pauses it. One still working is not touched, and is watched on."""
    import time as _time

    sessions = [_sess("worker-1", "working"), _sess("worker-2", "working")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    monkeypatch.setattr(U, "PAUSE_LOOK_S", 0.01)
    paused = []

    async def pause(title):
        paused.append(title)
        return True

    def soon(pred):
        end = _time.time() + 5
        while _time.time() < end and not pred():
            _time.sleep(0.01)
        return pred()

    monkeypatch.setattr(U, "_pause_now", pause)
    for t in ("worker-1", "worker-2"):
        asyncio.run(U.stop_row("agent:" + t, NOW))
    assert paused == []
    sessions[0]["activity"] = "idle"
    assert soon(lambda: paused == ["worker-1"])
    assert U._pause_watch is not None  # worker-2 is still on its turn
    sessions[1]["activity"] = "idle"
    assert soon(lambda: U._pause_watch is None)
    assert paused == ["worker-1", "worker-2"]


def test_stop_all_stops_every_row_and_leaves_no_agent_working(
    templates, switches, monkeypatch
):
    sessions = _fleet(templates, switches)
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    monkeypatch.setattr(
        D,
        "operate",
        lambda fid, op: F.mutate(fid, lambda x: x.update(state="cancelled")),
    )
    from backend.web.core import lanes as L

    def set_lane(title, lane, **kw):
        for s in sessions:
            if s["title"] == title:
                s["lane"] = (
                    None if lane == "leave" else {"target": lane, "owner": title}
                )

    monkeypatch.setattr(L, "set_lane", set_lane)
    closed, paused = [], []
    from backend.web.core import session_end

    def end_session(eng, title, **kw):
        # Closed (kept in Recently closed): its session leaves the list.
        assert kw == {"wipe": False}
        closed.append(title)
        sessions[:] = [s for s in sessions if s["title"] != title]

    monkeypatch.setattr(session_end, "end_session", end_session)

    class _Srv:
        ENGINE = object()

    import backend.web.server as srv_mod

    monkeypatch.setattr(srv_mod, "ENGINE", _Srv.ENGINE, raising=False)

    async def pause(title):
        paused.append(title)
        return True

    monkeypatch.setattr(U, "_pause_now", pause)
    out = asyncio.run(U.stop_all(NOW))
    assert out["failed"] == []
    assert out["parts"]["total"] == 10
    assert closed == ["old-work-review"]
    assert switches["intake"] is False
    # The working agents (one on a route, two on none) pause at their turn's end.
    for s in sessions:
        s["activity"] = "idle"
    asyncio.run(U.settle_pauses(NOW))
    assert sorted(paused) == ["api-auth", "worker-1", "worker-2"]
    rows = U.running_rows(NOW, sessions=sessions)
    assert [(r["id"], r["state"]) for r in rows if r["state"] != U.STOPPED] == []
    assert U.count_running(rows) == 0
    # Every row stayed on the page, stopped, with Start again (a closed
    # helper is gone: its session is in Recently closed).
    assert all(r["state"] == U.STOPPED for r in rows)


# ---- Stop all says what is true (newcomer judge 10, findings 3 and 10) -------------


def test_stop_all_with_one_working_agent_says_it_stops_when_its_turn_ends(
    templates, switches, monkeypatch
):
    """The judge's case: one agent working with no route. Stop all marks
    it; it is still in its turn — the answer names it as still working, the
    page counts it (never 0 over its row), and Stop it now pauses it at once."""
    sessions = [_sess("api-auth", "working")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    monkeypatch.setattr(U, "watch_pauses", lambda: None)
    paused = []

    async def pause(title):
        paused.append(title)
        return True

    monkeypatch.setattr(U, "_pause_now", pause)
    before = U.running_rows(NOW, sessions=sessions)
    lines = U.stop_all_lines(U.stop_all_parts(before), U.working_names(before))
    assert lines[0] == (
        "1 agent working with no route: "
        "api-auth stops when its turn ends (it is still working)."
    )
    out = asyncio.run(U.stop_all(NOW))
    assert paused == []  # its turn goes on
    assert out["finishing"] == [{"id": "agent:api-auth", "title": "api-auth"}]
    assert out["lines"][0].endswith(
        ": api-auth stops when its turn ends (it is still working)."
    )
    rows = U.running_rows(NOW, sessions=sessions)
    assert U.count_running(rows) == 1
    assert U.stop_all_parts(rows)["working"] == 0  # nothing left for Stop all
    assert U.stops_at_turn_end("api-auth") is True
    # Stop it now: paused at once, mid-turn; no longer counted or marked.
    got = asyncio.run(U.stop_now("agent:api-auth", NOW))
    assert paused == ["api-auth"]
    assert U.load_stops(NOW)["agent:api-auth"]["pending"] is False
    assert U.stops_at_turn_end("api-auth") is False
    sessions[0]["activity"] = "idle"
    rows = U.running_rows(NOW, sessions=sessions)
    assert U.count_running(rows) == 0 and got["row"]["id"] == "agent:api-auth"


def test_stop_now_is_for_an_agent_only(templates, switches, monkeypatch):
    sessions = [_sess("api-auth", "working")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    with pytest.raises(U.RunError) as err:
        asyncio.run(U.stop_now("template:nightly deps", NOW))
    assert err.value.status == 409
    with pytest.raises(U.RunError) as err:
        asyncio.run(U.stop_now("agent:gone", NOW))
    assert err.value.status == 404


def test_the_confirm_names_up_to_three_agents_then_counts():
    parts = {"working": 2, "total": 2}
    assert U.stop_all_lines(parts, ["api-auth", "docs"]) == [
        "2 agents working with no route: "
        "api-auth and docs stop when their turns end (they are still working)."
    ]
    four = ["a", "b", "c", "d"]
    assert U.stop_all_lines({"working": 4, "total": 4}, four) == [
        "4 agents working with no route stop when their turns end."
    ]
    # No names (an older caller): the count, still never "pause" alone.
    assert U.stop_all_lines({"working": 1, "total": 1}) == [
        "1 agent working with no route stops when its turn ends."
    ]


def test_the_routes_serve_stop_it_now(templates, switches, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import unattended as R

    sessions = [_sess("api-auth", "working")]
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    monkeypatch.setattr(U, "watch_pauses", lambda: None)

    async def pause(title):
        return True

    monkeypatch.setattr(U, "_pause_now", pause)
    app = FastAPI()
    app.include_router(R.router)
    c = TestClient(app)
    out = c.post("/api/unattended/running/stop-all?mine=1").json()
    assert out["finishing"] == [{"id": "agent:api-auth", "title": "api-auth"}]
    body = c.get("/api/unattended/running?mine=1").json()
    assert body["parts"]["working"] == 0
    row = next(r for r in body["rows"] if r["id"] == "agent:api-auth")
    assert body["count"] == 1 + body["parts"]["total"]
    assert row["finishing"] is True and row["what"].startswith("Stops when its turn")
    r = c.post("/api/unattended/running/agent:api-auth/now")
    assert r.status_code == 200
    assert c.post("/api/unattended/running/intake/now").status_code == 409


def test_a_session_row_carries_its_turn_end_mark(monkeypatch):
    """The phone and the sidebar read the mark off /api/instances."""
    assert U.stops_at_turn_end("api-auth") is False
    U.mark_stopped(
        "agent:api-auth", {"kind": "agent", "title": "api-auth", "pending": True}
    )
    assert U.stops_at_turn_end("api-auth") is True
    from pathlib import Path

    snap = Path(U.__file__).with_name("snapshot.py").read_text()
    assert '"stops_at_turn_end": _unattended.stops_at_turn_end(inst.Title),' in snap


def test_a_stopped_row_follows_a_renamed_session():
    U.mark_stopped(
        "agent:old", {"kind": "agent", "title": "old", "pending": False}, NOW
    )
    U.rename_stopped("old", "new")
    stops = U.load_stops(NOW)
    assert "agent:old" not in stops and stops["agent:new"]["title"] == "new"


def test_a_row_on_another_computer_is_named_by_its_device():
    assert U.split_row_id("mac-mini::route:api-auth") == ("mac-mini", "route:api-auth")
    assert U.split_row_id("route:api-auth") == ("", "route:api-auth")
    assert U.split_row_id("intake") == ("", "intake")
    assert U.split_row_id("mac-mini::intake") == ("mac-mini", "intake")


def test_the_routes_serve_the_list(templates, switches, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import unattended as R

    sessions = _fleet(templates, switches)
    monkeypatch.setattr(U, "_snapshot", lambda: sessions)
    app = FastAPI()
    app.include_router(R.router)
    c = TestClient(app)
    body = c.get("/api/unattended/running?mine=1").json()
    assert body["count"] == 10 and len(body["rows"]) == 10
    assert body["parts"]["total"] == 10
    r = c.post("/api/unattended/running/template:nightly deps/stop")
    assert r.status_code == 200 and r.json()["row"]["state"] == "stopped"
    assert c.post("/api/unattended/running/nothing:here/stop").status_code == 404
    # The old list is where it was.
    assert c.get("/api/unattended").status_code == 200


# ---- every computer of yours (judge 3, newcomer finding 2) -------------------------


@pytest.fixture
def computers(monkeypatch):
    """Two linked computers: mac-mini (paired by a token, reachable) and
    work-pc (a fleet member, offline 2 h), plus a MindFlock that only shares
    the tailnet. What each answers is set per test in ``answers``."""
    from backend.web.core import fleet
    from backend.web.core import remote

    devs = {
        "mac-mini": {"key": "mac-mini", "host": "mac-mini", "reachable": True},
        "stranger": {"key": "stranger", "host": "stranger", "reachable": True},
    }
    asked: list = []
    answers: dict = {}

    async def get_json(dev, path, timeout=3.0):
        asked.append((dev["key"], path))
        got = answers.get(dev["key"])
        if isinstance(got, Exception):
            raise got
        return got if got is not None else (0, None)

    monkeypatch.setattr(U, "running_rows", lambda now=None: [])
    monkeypatch.setattr(
        remote, "connected_devices", lambda: [dict(d) for d in devs.values()]
    )
    monkeypatch.setattr(remote, "is_linked", lambda d: d.get("key") != "stranger")
    monkeypatch.setattr(remote, "paired_tokens", lambda: {"mac-mini": "t"})
    monkeypatch.setattr(fleet, "live_members", lambda: {"work-pc": {"host": "work-pc"}})
    monkeypatch.setattr(remote, "self_identity", lambda: {"key": "laptop"})
    monkeypatch.setattr(
        remote,
        "find_device",
        lambda k: (
            {"key": "work-pc", "host": "work-pc", "reachable": False}
            if k == "work-pc"
            else None
        ),
    )
    monkeypatch.setattr(
        remote, "last_seen", lambda k: NOW - 2 * 3600 if k == "work-pc" else 0.0
    )
    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(
        remote,
        "merged_instances",
        lambda: [
            {
                "device": "mac-mini",
                "title": "mac-mini::docs-search",
                "display_title": "docs-search",
                "activity": "working",
            },
            {
                "device": "mac-mini",
                "title": "mac-mini::idle-one",
                "display_title": "idle-one",
                "activity": "idle",
            },
        ],
    )
    return {"asked": asked, "answers": answers}


def test_an_agent_on_a_computer_paired_by_token_is_listed(computers):
    computers["answers"]["mac-mini"] = (
        200,
        {
            "device": "mac-mini",
            "rows": [
                {
                    "id": "agent:docs-search",
                    "group": "working",
                    "name": "docs-search",
                    "title": "docs-search",
                    "state": "running",
                    "stop": "Pause",
                }
            ],
        },
    )
    rows, unheard = asyncio.run(U.running_answer(NOW))
    assert [r["id"] for r in rows] == ["mac-mini::agent:docs-search"]
    assert rows[0]["device"] == "mac-mini" and rows[0]["device_name"] == "mac-mini"
    # Stop all counts it, and says so.
    assert U.stop_all_parts(rows)["working"] == 1
    # The offline one is still said; the stranger is never asked.
    assert [c["key"] for c in unheard] == ["work-pc"]
    assert all(k != "stranger" for k, _ in computers["asked"])


def test_a_computer_that_does_not_answer_or_is_offline_is_said(computers):
    rows, unheard = asyncio.run(U.running_answer(NOW))
    assert rows == []
    by = {c["key"]: c for c in unheard}
    assert by["mac-mini"]["why"] == "no_answer"
    assert by["mac-mini"]["working"] == ["docs-search"]
    # Short, one line each; what "not reached" means is said once
    # (newcomer judge 4, finding 5: two near-identical sentences).
    assert by["mac-mini"]["line"] == (
        "mac-mini: didn't answer. Last seen working there: docs-search."
    )
    # When it was last heard from, when that is known.
    heard = dict(by["mac-mini"], last_seen=NOW - 120)
    assert U.computer_line(heard, NOW) == (
        "mac-mini: didn't answer just now, last heard from 2 min ago. "
        "Last seen working there: docs-search."
    )
    assert by["work-pc"]["why"] == "offline"
    assert by["work-pc"]["line"] == "work-pc: offline, last seen 2 h ago."
    # One plain sentence (judge 6 newcomer, words read twice).
    assert U.not_reached_line(unheard) == (
        "Stop all can't reach mac-mini or work-pc, so anything running by "
        "itself there keeps running, including docs-search on mac-mini."
    )
    assert U.not_reached_line([{"key": "k", "name": "mini"}]) == (
        "Stop all can't reach mini, so anything running by itself there keeps running."
    )
    assert U.not_reached_line(unheard).count(". ") == 0
    assert U.not_reached_line([]) == ""


def test_many_agents_working_there_are_named_short():
    line = U.computer_line(
        {
            "key": "k",
            "name": "mac-mini",
            "why": "no_answer",
            "working": ["a", "b", "c", "d", "e"],
        },
        NOW,
    )
    assert line == "mac-mini: didn't answer. Last seen working there: a, b, c +2."


def test_a_computer_that_refuses_the_connection_is_said_too(computers):
    computers["answers"]["mac-mini"] = OSError("connection refused")
    _, unheard = asyncio.run(U.running_answer(NOW))
    assert {c["key"]: c["why"] for c in unheard} == {
        "mac-mini": "no_answer",
        "work-pc": "offline",
    }


def test_the_routes_carry_the_computers_and_stop_all_names_the_unreachable(
    computers, monkeypatch
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import unattended as R

    async def no_stop():
        return {"parts": U.stop_all_parts([]), "line": "", "failed": []}

    monkeypatch.setattr(U, "stop_all", no_stop)
    relayed: list = []

    async def relay(device, path):
        relayed.append(device)
        return 200, {"parts": {"working": 1, "total": 1}, "failed": []}

    monkeypatch.setattr(U, "relay", relay)
    app = FastAPI()
    app.include_router(R.router)
    c = TestClient(app)
    body = c.get("/api/unattended/running").json()
    assert {x["key"] for x in body["computers"]} == {"mac-mini", "work-pc"}
    # ?mine=1 (what the others ask) never fans out.
    assert c.get("/api/unattended/running?mine=1").json()["computers"] == []
    out = c.post("/api/unattended/running/stop-all").json()
    # Stop all reaches mac-mini (linked, reachable), not the stranger, and
    # says work-pc could not be reached.
    assert relayed == ["mac-mini"]
    assert out["parts"]["working"] == 1
    assert [x["key"] for x in out["computers"]] == ["work-pc"]
    assert out["computers"][0]["line"].startswith("work-pc: offline")
    assert out["not_reached"].startswith("Stop all can't reach work-pc,")
    assert body["not_reached"].startswith("Stop all can't reach ")
    assert body["lines"] == U.stop_all_lines(body["parts"])


def test_remote_control_off_is_said_in_its_own_words():
    line = U.computer_line({"key": "k", "name": "mac-mini", "why": "no_control"}, NOW)
    assert line == "mac-mini: remote control is off there."


def test_a_computer_that_answers_but_has_no_such_list_is_connected(computers):
    """Judge 8 daily, finding 4: a linked computer that answers (Settings:
    Connected; its sessions listed) but has no Running-by-itself list (an
    older MindFlock: a 404) was said to have "didn't answer". It is
    connected; only that list can't be read there."""
    computers["answers"]["mac-mini"] = (404, None)
    _, unheard = asyncio.run(U.running_answer(NOW))
    by = {c["key"]: c for c in unheard}
    assert by["mac-mini"]["why"] == "no_list"
    assert by["mac-mini"]["line"].startswith(
        "mac-mini: connected, but it can't list what runs by itself there."
    )
    assert "didn't answer" not in by["mac-mini"]["line"]
    line = U.computer_line(
        {"key": "k", "name": "mac-mini", "why": "no_list", "version": "0.24.0"}, NOW
    )
    assert line == (
        "mac-mini: connected, but MindFlock 0.24.0 there can't list what runs "
        "by itself."
    )


def test_stop_all_names_the_computer_that_did_not_answer_and_counts_its_agent(
    computers, monkeypatch
):
    """Judge 11, finding 6: mac-mini answered the list with nothing while
    docs-search worked there; the question never named or counted it, and
    the toast said "Stopped all but 1: it didn't answer" without a name."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import unattended as R

    async def no_stop():
        return {"parts": U.stop_all_parts([]), "line": "", "failed": []}

    monkeypatch.setattr(U, "stop_all", no_stop)
    # mac-mini answers the list, but with no rows.
    computers["answers"]["mac-mini"] = (200, {"device": "mac-mini", "rows": []})

    async def relay(device, path):
        return 0, {}

    monkeypatch.setattr(U, "relay", relay)
    app = FastAPI()
    app.include_router(R.router)
    c = TestClient(app)
    body = c.get("/api/unattended/running").json()
    assert body["parts"]["working"] == 1 and body["parts"]["total"] == 1
    assert (
        "docs-search is working on mac-mini: Stop all asks mac-mini to pause it."
        in body["lines"]
    )
    out = c.post("/api/unattended/running/stop-all").json()
    failed = [f for f in out["failed"] if f["id"] == "mac-mini"]
    assert failed and failed[0]["detail"] == (
        "mac-mini didn't answer: docs-search is still working there"
    )
    assert failed[0]["computer"] == "mac-mini"
    assert U.failed_computer_detail("work-pc", []) == (
        "work-pc didn't answer: what runs by itself there keeps running"
    )
