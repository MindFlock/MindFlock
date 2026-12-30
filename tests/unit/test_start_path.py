"""The one start path (SPEC §8.5, T-052): ``POST /api/instances`` takes the
route (``plan`` + ``start_at``) and starts it on the new session, picks the
account from the agent's pool when none is named, and says where every start
came from in one ``session.started`` event. Ideas, Scheduled, a route's own
session and Incoming's starts all say so too. Temp stores and fakes only."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core import lanes as L
from backend.web.core import session_create as SC
from tests.unit.test_webui import _stub_create

client = TestClient(server.app)

ROUTE = [
    {"kind": "agent", "title": "Agent works"},
    {"kind": "notify", "title": "Run the tests", "config": {"text": "go"}},
    {"kind": "you", "title": "Approve", "config": {"text": "ok?"}},
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "autopilot.json"))
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    monkeypatch.setattr(server, "_seed_event_snapshot", lambda t: None)
    captured: list = []
    _stub_create(monkeypatch, captured, git_enabled=True)
    # A session just made is still loading: its Agent stop is that work.
    monkeypatch.setattr(D, "_fasttrack_to_absorb", lambda title: None)
    monkeypatch.setattr(D, "_repo_root", lambda title: "/repo")
    monkeypatch.setattr(D, "wake", lambda: None)
    monkeypatch.delattr(D, "preflight", raising=False)
    # No pool unless a test sets one up.
    monkeypatch.setattr(SC, "pool_account", lambda program, automatic=False: None)
    events: list = []
    real_emit = server._events.BUS.emit

    def _emit(event, *a, **kw):
        events.append((event, kw))
        return real_emit(event, *a, **kw)

    monkeypatch.setattr(server._events.BUS, "emit", _emit)
    return {"instances": instances, "captured": captured, "events": events}


def _started(env):
    return [kw["data"] for ev, kw in env["events"] if ev == "session.started"]


def _route():
    return F.save_plan({"name": "Ship it", "steps": [dict(s) for s in ROUTE]})


def _create(payload, **kw):
    return asyncio.run(SC.create_result(dict(payload), **kw))


BASE = {"program": "bash", "repo_path": "/tmp/x", "prompt": "add a health check"}


# --------------------------------------------------------------------------- #
# plan + start_at
# --------------------------------------------------------------------------- #
def test_a_start_with_a_plan_is_on_its_route_at_once(env):
    plan = _route()
    status, body = _create(dict(BASE, title="health", plan=plan["id"]))
    assert status == 202, body
    f = F.for_session("health")
    assert f is not None and f["plan_id"] == plan["id"]
    assert body["route"] == {"plan": plan["id"], "flight": f["id"]}
    # The agent's first turn (the task just typed) IS the Agent stop: it runs.
    assert f["cursor"] == 0
    assert f["step_states"][f["steps"][0]["id"]]["state"] == "running"
    assert f["by"] == "user"
    (ev,) = _started(env)
    assert ev["from"] == "new" and ev["title"] == "health"
    assert ev["route"] == plan["id"]


def test_the_route_flight_exists_before_the_answer(env):
    """The tile's route strip reads the session's flight: it is there by the
    time the 202 is (no second call, no wait for a poll)."""
    plan = _route()
    seen: list = []
    real = SC._start_route

    async def _spy(title, route, by):
        out = await real(title, route, by)
        seen.append(F.for_session(title))
        return out

    import unittest.mock as um

    with um.patch.object(SC, "_start_route", _spy):
        status, _body = _create(dict(BASE, title="strip", plan=plan["id"]))
    assert status == 202 and seen and seen[0]["plan_id"] == plan["id"]


def test_start_at_starts_at_that_stop(env):
    plan = _route()
    second = plan["steps"][1]["id"]
    status, body = _create(dict(BASE, title="later", plan=plan["id"], start_at=second))
    assert status == 202, body
    f = F.for_session("later")
    assert f["steps"][f["cursor"]]["id"] == second


@pytest.mark.parametrize(
    "extra, code, field",
    [
        ({"plan": "no-such-route"}, "unknown_plan", "plan"),
        ({"plan": ["agent"]}, "bad_plan", "plan"),
        ({"start_at": "s2"}, "bad_plan", "start_at"),
        ({"from": "elsewhere"}, "bad_from", "from"),
    ],
)
def test_a_bad_route_is_refused_before_anything_is_made(env, extra, code, field):
    status, body = _create(dict(BASE, title="nope", **extra))
    assert status == 400, body
    assert body["code"] == code and body["field"] == field
    assert env["instances"] == {}
    assert _started(env) == []


def test_a_stop_the_route_does_not_have_is_refused(env):
    plan = _route()
    status, body = _create(dict(BASE, title="nope", plan=plan["id"], start_at="zz"))
    assert status == 400 and body["code"] == "unknown_step"
    assert body["field"] == "start_at"
    assert env["instances"] == {}


def test_the_drivers_pre_check_refuses_before_the_create(env, monkeypatch):
    plan = _route()
    monkeypatch.setattr(
        D,
        "preflight",
        lambda *a, **k: [{"field": "steps[1].config.where", "detail": "no staging"}],
        raising=False,
    )
    status, body = _create(dict(BASE, title="nope", plan=plan["id"]))
    assert status == 400 and body["code"] == "preflight"
    assert body["error"] == "no staging" and body["problems"]
    assert env["instances"] == {}


@pytest.mark.parametrize("plan", [None, "", L.JUST_THE_AGENT])
def test_just_the_agent_starts_nothing_after_it(env, plan):
    payload = dict(BASE, title="plain")
    if plan is not None:
        payload["plan"] = plan
    status, body = _create(payload)
    assert status == 202
    assert "route" not in body
    assert F.for_session("plain") is None
    (ev,) = _started(env)
    assert ev["route"] == ""


def test_no_plan_never_reads_a_repositorys_default(env, monkeypatch):
    """A saved 0.x "goes as far as" must not ship a new session: with no
    ``plan`` the server applies no default route (New sends the one it
    preselected)."""
    called: list = []
    monkeypatch.setattr(L, "default_route", lambda *a, **k: called.append(a) or "x")
    monkeypatch.setattr(
        L, "arm_session", lambda *a, **k: called.append(("arm", a)), raising=False
    )
    status, body = _create(dict(BASE, title="plain"))
    assert status == 202 and "route" not in body
    assert called == [] and F.for_session("plain") is None


def test_a_lane_route_arms_the_sessions_lane_before_its_workspace(env, monkeypatch):
    """A session just made has no worktree yet: the lane is armed the way a
    scheduled template run arms its new session (no workspace required),
    with the /lane route's own refusals asked first."""
    armed: list = []
    monkeypatch.setattr(server, "git_available", lambda: True)
    monkeypatch.setattr(server, "_lane_refusal", lambda title, lane: None)
    monkeypatch.setattr(server, "_publish_autopilot", lambda title: None)
    monkeypatch.setattr(
        L, "arm_session", lambda title, lane, **kw: armed.append((title, lane, kw))
    )
    route = next(iter(L._LANE_OF_ROUTE))
    status, body = _create(dict(BASE, title="laned", plan=route))
    assert status == 202, body
    assert armed == [
        ("laned", L.lane_of_route(route), {"require_workspace": False, "by": "user"})
    ]
    assert body["route"] == {"plan": route, "flight": None}
    assert F.for_session("laned") is None


def test_a_lane_route_keeps_the_lane_routes_refusals(env, monkeypatch):
    from fastapi.responses import JSONResponse

    monkeypatch.setattr(server, "git_available", lambda: True)
    monkeypatch.setattr(
        server,
        "_lane_refusal",
        lambda title, lane: JSONResponse({"error": "api works here"}, 409),
    )
    monkeypatch.setattr(
        L, "arm_session", lambda *a, **k: pytest.fail("refused: never armed")
    )
    route = next(iter(L._LANE_OF_ROUTE))
    status, body = _create(dict(BASE, title="laned", plan=route))
    assert status == 202
    assert body["route"] == {"plan": route, "error": "api works here"}
    monkeypatch.setattr(server, "git_available", lambda: False)
    status, body = _create(dict(BASE, title="laned-2", plan=route))
    assert "needs git" in body["route"]["error"]


def test_a_lane_route_needs_a_project(env):
    route = next(iter(L._LANE_OF_ROUTE))
    status, body = _create({"program": "bash", "general": True, "plan": route})
    assert status == 400 and body["code"] == "needs_project"
    route_stops = _create(
        dict(BASE, title="x", plan=route, start_at="s1")
    )  # a lane route has no stops
    assert route_stops[0] == 400 and route_stops[1]["code"] == "unknown_step"


def test_a_route_that_fails_after_the_create_keeps_the_session(env, monkeypatch):
    plan = _route()

    async def _boom(body, absorbed=None):
        raise F.FlightError("in_flight", 409, "already on a route")

    monkeypatch.setattr(D, "start", _boom)
    status, body = _create(dict(BASE, title="kept", plan=plan["id"]))
    assert status == 202
    assert body["route"] == {"plan": plan["id"], "error": "already on a route"}
    assert "kept" in env["instances"]


def test_the_http_route_takes_plan(env):
    plan = _route()
    r = client.post(
        "/api/instances",
        json=dict(BASE, title="over-http", plan=plan["id"], start_anyway=True),
    )
    assert r.status_code == 202, r.text
    assert r.json()["route"]["plan"] == plan["id"]
    assert F.for_session("over-http")["plan_id"] == plan["id"]


def test_a_queued_create_hears_a_bad_route_before_it_waits(env):
    refused, _ctx = asyncio.run(SC.preflight(dict(BASE, plan="no-such-route")))
    assert refused is not None and refused.status_code == 400


# --------------------------------------------------------------------------- #
# from: one event per start
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "payload, auto, want",
    [
        ({"from": "idea"}, "", "idea"),
        ({"from": "sent"}, "", "sent"),
        ({"from": "incoming"}, "", "incoming"),
        ({}, "", "new"),
        ({"spawned": True}, "", "agent"),
        ({}, "flight", "route"),
        ({}, "schedule", "schedule"),
        ({"from": "idea"}, "schedule", "idea"),
    ],
)
def test_session_started_says_where_it_came_from(env, monkeypatch, payload, auto, want):
    monkeypatch.setattr(SC._launch_gate, "admit", lambda key, intent="": (True, "", ""))
    status, body = _create(dict(BASE, title="src", **payload), auto=auto)
    assert status == 202, body
    (ev,) = _started(env)
    assert ev["from"] == want and ev["title"] == "src"
    assert ev["program"] == ""  # the stubbed row carries no program


def test_a_refused_create_emits_nothing(env):
    env["instances"]["taken"] = object()
    status, _body = _create(dict(BASE, title="taken"))
    assert status == 409
    assert _started(env) == []


def test_an_incoming_start_names_the_route_intake_armed(env):
    plan = _route()
    F.arm_pending("sc-1-csv", plan["id"], {"kind": "ticket", "id": "1"})
    SC.note_started("sc-1-csv", "incoming", program="claude")
    (ev,) = _started(env)
    assert ev == {
        "from": "incoming",
        "title": "sc-1-csv",
        "program": "claude",
        "route": plan["id"],
    }


def test_every_intake_start_emits_session_started():
    import inspect

    from backend.web.core import epic_start, issue_start, pr_review, ticket_start

    for mod in (ticket_start, issue_start, epic_start, pr_review):
        src = inspect.getsource(mod)
        assert '_session_create.note_started(title, "incoming"' in src, mod


def test_an_idea_starts_from_ideas():
    from backend.web.core import idea_backlog as IB

    src = __import__("inspect").getsource(IB.start_idea)
    assert 'payload["from"] = "idea"' in src


def test_a_scheduled_run_starts_from_schedule(monkeypatch):
    from backend.web.core import template_schedule as TS

    seen: list = []

    async def _fake(payload, **kw):
        seen.append((payload, kw))
        return 202, {"title": payload.get("title")}

    monkeypatch.setattr(SC, "create_result", _fake)
    asyncio.run(TS._default_create({"title": "nightly"}))
    assert seen[0][0]["from"] == "schedule"


def test_a_route_started_from_routes_makes_its_session_from_new(env, monkeypatch):
    plan = _route()
    seen: list = []

    async def _fake(payload):
        seen.append(payload)
        title = "made-%d" % len(seen)
        env["instances"][title] = object()
        return title

    monkeypatch.setattr(D, "_create_session", _fake)
    monkeypatch.setattr(D, "_session_busy", lambda title: "")
    asyncio.run(D.start({"plan_id": plan["id"], "repo_path": "/repo"}))
    asyncio.run(
        D.start({"plan_id": plan["id"], "repo_path": "/repo", "by": "schedule"})
    )
    assert [p["from"] for p in seen] == ["new", "schedule"]


# --------------------------------------------------------------------------- #
# the account: next with room
# --------------------------------------------------------------------------- #
def test_no_account_named_takes_the_pools_pick(env, monkeypatch):
    pick = {"profile_id": "work", "label": "Work", "from": "Personal", "why": "early"}
    asked: list = []

    def _pool(program, automatic=False):
        asked.append((program, automatic))
        return dict(pick)

    monkeypatch.setattr(SC, "pool_account", _pool)
    monkeypatch.setattr(server, "_profile_id_error", lambda pid: "")
    status, body = _create(dict(BASE, title="acct"))
    assert status == 202, body
    assert body["account"] == pick
    assert env["captured"][-1].profile_id == "work"
    assert asked == [("bash", False)]
    (ev,) = _started(env)
    assert ev["account"] == pick


def test_a_named_account_is_never_changed(env, monkeypatch):
    asked: list = []
    monkeypatch.setattr(
        SC, "pool_account", lambda program, automatic=False: asked.append(1)
    )
    status, body = _create(dict(BASE, title="mine", profile_id="default"))
    assert status == 202 and "account" not in body
    assert asked == []


def test_an_automatic_start_asks_as_automatic(env, monkeypatch):
    asked: list = []
    monkeypatch.setattr(
        SC,
        "pool_account",
        lambda program, automatic=False: asked.append(automatic) or None,
    )
    monkeypatch.setattr(SC._launch_gate, "admit", lambda key, intent="": (True, "", ""))
    _create(dict(BASE, title="auto"), auto="schedule")
    assert asked == [True]


class _Pool:
    """A pool (two accounts unless ``spare``) and the readings the pick looks
    at: ``pct`` is the default account's 5-hour reading, ``others`` each
    other account's (none: unknown). The chooser's walk names the account
    after the one it is given, in order, skipping none."""

    def __init__(
        self,
        monkeypatch,
        *,
        pct=None,
        cooling=None,
        reserve="",
        on_limit="switch",
        others=None,
        spare=False,
    ):
        from backend.providers import auth_profiles as ap
        from backend.providers import profile_home as ph

        self.walks: list = []
        order = ["default", "work"] + (["spare"] if spare else [])
        labels = {"default": "your own login", "work": "Work", "spare": "Spare"}
        pool = {
            "agent": "claude",
            "order": order,
            "labels": {k: labels[k] for k in order},
            "policy": "in_order",
            "reserve_id": reserve,
            "early_pct": 90,
            "on_limit": on_limit,
            "left_out": [],
        }
        monkeypatch.setattr(ap, "pool", lambda name: pool if name == "claude" else None)
        monkeypatch.setattr(ap, "effective_profile_id", lambda pid: "")
        monkeypatch.setattr(ph, "spec_for", lambda name: object())
        monkeypatch.setattr(ph, "cooling_until", lambda name, pid, now: cooling)
        pcts = {"": pct, **(others or {})}

        def _reading(name, pid):
            v = pcts.get(pid)
            return None if v is None else {"percent_used": v, "fetched_at": 1_000.0}

        monkeypatch.setattr(ph, "_reading", _reading)

        def _walk(program, pid, now=None, automatic=False):
            self.walks.append((program, pid, automatic))
            i = order.index(pid or "default")
            nxt = order[(i + 1) % len(order)]
            if nxt == "default":
                return {"profile_id": None, "label": ""}
            return {"profile_id": nxt, "label": labels[nxt]}

        monkeypatch.setattr(ph, "limit_swap_target", _walk)


@pytest.mark.parametrize(
    "kw, automatic, why",
    [
        ({"pct": 95}, False, "early"),
        ({"pct": 100}, False, "limit"),
        ({"cooling": 2_000.0}, False, "limit"),
        ({"reserve": "default"}, True, "kept"),
    ],
)
def test_the_pool_moves_a_new_start_to_the_next_with_room(
    monkeypatch, kw, automatic, why
):
    pool = _Pool(monkeypatch, **kw)
    got = SC.pool_account("claude", automatic=automatic, now=1_100.0)
    assert got == {
        "profile_id": "work",
        "label": "Work",
        "from": "your own login",
        "why": why,
    }
    assert pool.walks == [("claude", "", automatic)]


@pytest.mark.parametrize(
    "kw, automatic",
    [
        ({"pct": 42}, False),
        ({}, False),
        ({"reserve": "default"}, False),  # a person's start may use the kept one
    ],
)
def test_the_default_account_stays_while_it_has_room(monkeypatch, kw, automatic):
    pool = _Pool(monkeypatch, **kw)
    assert SC.pool_account("claude", automatic=automatic, now=1_100.0) is None
    assert pool.walks == []


@pytest.mark.parametrize("on_limit", ["ask", "wait", ""])
def test_a_pool_that_does_not_switch_by_itself_keeps_the_default(monkeypatch, on_limit):
    """Only a pool set to switch changes a start's account; "Ask me" and
    "Wait" leave it on the default even at the limit."""
    pool = _Pool(monkeypatch, pct=100, cooling=2_000.0, on_limit=on_limit)
    assert SC.pool_account("claude", now=1_100.0) is None
    assert pool.walks == []


def test_an_old_reading_says_nothing(monkeypatch):
    _Pool(monkeypatch, pct=99)
    # fetched at 1000, now 1000 + 31 min: too old to say it is spent.
    assert SC.pool_account("claude", now=1_000.0 + 31 * 60) is None


def test_no_other_account_with_room_stays_on_the_default(monkeypatch):
    from backend.providers import profile_home as ph

    _Pool(monkeypatch, pct=97)
    monkeypatch.setattr(
        ph, "limit_swap_target", lambda *a, **k: {"profile_id": None, "label": ""}
    )
    assert SC.pool_account("claude", now=1_100.0) is None


def test_a_pool_of_one_is_never_read(monkeypatch):
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    monkeypatch.setattr(ap, "pool", lambda name: {"order": ["default"], "labels": {}})
    monkeypatch.setattr(
        ph, "_reading", lambda *a: pytest.fail("a pool of one is not read")
    )
    assert SC.pool_account("claude") is None
    monkeypatch.setattr(ap, "pool", lambda name: None)
    assert SC.pool_account("aider") is None


def test_an_account_nearly_full_itself_is_walked_past(monkeypatch):
    """Personal at 92 %, Work at 95 %, Spare at 10 %: the start goes to Spare,
    not to the account with even less room."""
    pool = _Pool(monkeypatch, pct=92, others={"work": 95, "spare": 10}, spare=True)
    got = SC.pool_account("claude", now=1_100.0)
    assert got["profile_id"] == "spare" and got["why"] == "early"
    assert pool.walks == [("claude", "", False), ("claude", "work", False)]


def test_an_early_switch_never_moves_to_less_room(monkeypatch):
    """Personal at 92 %, Work at 95 %: stay on Personal."""
    _Pool(monkeypatch, pct=92, others={"work": 95})
    assert SC.pool_account("claude", now=1_100.0) is None


def test_at_the_limit_the_fullest_other_account_still_beats_none(monkeypatch):
    """Personal spent: Work at 96 % still takes the start (the chooser left
    out every spent account already)."""
    _Pool(monkeypatch, pct=100, others={"work": 96})
    got = SC.pool_account("claude", now=1_100.0)
    assert got["profile_id"] == "work" and got["why"] == "limit"


def test_when_every_other_is_past_the_switch_the_most_room_wins(monkeypatch):
    _Pool(monkeypatch, pct=99, others={"work": 97, "spare": 93}, spare=True)
    assert SC.pool_account("claude", now=1_100.0)["profile_id"] == "spare"


def test_new_reads_what_a_start_would_pick(monkeypatch):
    """``next_with_room`` names the account New preselects: Work while the
    default is at 92 %, the default itself (``why`` "") while it has room."""
    _Pool(monkeypatch, pct=92)
    assert SC.next_with_room("claude", now=1_100.0) == {
        "profile_id": "work",
        "label": "Work",
        "from": "your own login",
        "why": "early",
    }
    _Pool(monkeypatch, pct=40)
    assert SC.next_with_room("claude", now=1_100.0) == {
        "profile_id": "default",
        "label": "your own login",
        "from": "your own login",
        "why": "",
    }
    _Pool(monkeypatch, pct=92, on_limit="wait")
    assert SC.next_with_room("claude", now=1_100.0)["why"] == ""


def test_one_account_shows_new_nothing_new(monkeypatch):
    from backend.providers import auth_profiles as ap

    monkeypatch.setattr(ap, "pool", lambda name: {"order": ["default"], "labels": {}})
    assert SC.next_with_room("claude") is None
    assert SC.next_with_room_all() == {}


def test_the_accounts_list_carries_the_pick_for_new(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    _Pool(monkeypatch, pct=92)
    monkeypatch.setattr(SC.time, "time", lambda: 1_100.0)
    body = TestClient(server.app).get("/api/settings/auth-profiles").json()
    assert body["next_with_room"]["claude"]["profile_id"] == "work"


def test_an_intake_start_finds_its_project_from_the_tickets_words(monkeypatch):
    """Intake's starts make their session outside create(): note_started
    hands the ticket's text to core.projects, which joins the project it
    fits and keeps the people it names (from: ticket)."""
    from types import SimpleNamespace

    from backend.web.core import projects as _projects

    inst = SimpleNamespace(lineage_id="l-41", Task="Requested by Lena: CSV", Prompt="")
    srv = SC._server()
    monkeypatch.setitem(srv.ENGINE.instances, "sc-41-csv", inst)
    got = []
    monkeypatch.setattr(
        _projects, "on_session_created", lambda lid, **kw: got.append((lid, kw))
    )
    SC.note_started("sc-41-csv", "incoming", program="claude")
    assert got == [
        ("l-41", {"prompt": "Requested by Lena: CSV", "project": "", "ticket": True})
    ]
    got.clear()
    SC.note_started("sc-41-csv", "new", program="claude")
    assert got == []  # create() joins its own sessions


def test_every_start_through_create_says_which_project_it_joined():
    import inspect

    src = inspect.getsource(SC._create)
    assert 'project=str(payload.get("project_id") or "")' in src
    assert 'body["project_id"] = joined' in src
