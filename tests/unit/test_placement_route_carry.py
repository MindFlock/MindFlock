"""A route's session and an Incoming ticket's session may start on another
computer with their route (T-111; core.placement_apply "A start that carries
its route and its ticket"). The rules, in words, and the pieces around the
hand-over; the hand-over itself over loopback is
tests/integration/test_placement_carried_routes.py.

Pinned here: what stays on this computer and why (a person's start, an
agent's, a route that needs the tracker or a secret, a ticket with files,
no remote, its branch here); the receiving side refuses a route that did
not come from one of your computers and cancels the route it armed when the
create is refused; the route driver arms nothing here when its session went
elsewhere; the capability report says what this computer can take; the
ticket pipeline does the tracker's write-back once, here, and starts
nothing while it is not known whether the other computer started it.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.responses import JSONResponse

from backend.web.core import flights as F
from backend.web.core import placement_apply as A

STEPS = [
    {"kind": "agent", "title": "Fix it", "config": {"prompt": "Fix it"}},
    {"kind": "ship", "title": "Push", "config": {"lane": "push"}},
]


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(tmp_path / "u.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_REQUESTS_FILE", str(tmp_path / "r.json"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    from backend.web.core import placement_log as L

    monkeypatch.setitem(L.FAIR_SHARE, "mod", False)
    monkeypatch.setattr(A, "_local_exists", lambda t: False)
    yield


def block(steps=None, **kw):
    plan = {"id": "p1", "name": "Nightly", "steps": F.normalize_steps(steps or STEPS)}
    return A.route_block(plan, by=kw.pop("by", "schedule"), **kw)


# --------------------------------------------------------------------------- #
# What stays here, and why
# --------------------------------------------------------------------------- #
def test_a_route_session_stays_unless_its_route_travels_with_it():
    bare = {"title": "x", "from": "route"}
    assert A.held_stays(bare, "flight") == "its route is flown on this computer"
    carried = dict(bare, route_start=block())
    assert A.held_stays(carried, "flight") == ""
    # A person's start and an agent's never go.
    assert (
        A.held_stays(dict(carried, **{"from": "new"}), "flight")
        == "only automatic starts go to another computer"
    )
    assert (
        A.held_stays(dict(carried, parent="lead"), "flight")
        == "a worker stays with its lead"
    )


def test_a_route_that_needs_this_computer_stays_and_says_why():
    ticket = {"kind": "ticket", "source": "shortcut", "id": "1"}
    with_ticket_stop = STEPS + [{"kind": "ticket", "title": "Move it", "config": {}}]
    assert A.route_stays(F.normalize_steps(with_ticket_stop), ticket) == (
        "its route updates the ticket (Move it), and only this computer signs in "
        "to the tracker"
    )
    # Without a ticket the Ticket stop is skipped: nothing needs the tracker.
    assert (
        A.route_stays(F.normalize_steps(with_ticket_stop), {"kind": "schedule"}) == ""
    )
    secret = [
        {
            "kind": "call",
            "title": "Ping",
            "config": {"url": "https://x", "headers": "X-Key: 1"},
        }
    ]
    assert "headers that may hold a secret" in A.route_stays(secret, None)
    plain_call = [{"kind": "call", "config": {"url": "https://x"}}]
    assert A.route_stays(plain_call, None) == ""
    assert "for a call to this computer" in A.route_stays([{"kind": "listen"}], None)
    carried = {
        "from": "route",
        "route_start": block(with_ticket_stop, subject=ticket),
    }
    assert "signs in to the tracker" in A.held_stays(carried, "flight")


def test_a_ticket_that_needs_this_computer_stays_and_says_why():
    base = {"repo_url": "https://github.com/acme/api", "branch": "feature/sc-1/x"}
    assert A.ticket_stays(base) == ""
    assert A.ticket_stays(dict(base, attachments=1)) == (
        "its ticket has 1 attached file, and they are downloaded only on this "
        "computer"
    )
    assert A.ticket_stays(dict(base, repo_url="")) == (
        "its repository has no remote address, so only this computer has it"
    )
    assert A.ticket_stays(dict(base, branch_here=True)) == (
        "its branch feature/sc-1/x already has work on this computer"
    )
    assert A.ticket_stays(dict(base, red_zones=True)) == (
        "its repository has red zones or Plan first set on this computer"
    )
    payload = {"from": "incoming", "ticket": dict(base, attachments=3)}
    assert "3 attached files" in A.held_stays(payload, "ticket")


def test_the_route_block_is_plain_data_with_no_path_or_credential():
    b = block(subject={"kind": "schedule"}, seeded=True, note="carried on")
    assert b["v"] == A.CARRY_V and b["by"] == "schedule" and b["seeded"] is True
    assert set(b) == {
        "v",
        "plan",
        "start_at",
        "subject",
        "by",
        "start_on",
        "seeded",
        "no_prompt",
        "note",
        "auto",
    }
    assert set(b["plan"]) == {"id", "name", "steps"}
    json.dumps(b)  # travels as JSON


def test_this_computer_says_it_can_take_a_route_and_a_ticket(monkeypatch):
    from backend.web.core import placement_caps as C

    monkeypatch.setattr(C, "_safe", lambda *a, **k: None)
    C._reset_for_tests()
    try:
        assert C.collect()["starts"] == ["route", "ticket", "launch"]
    finally:
        C._reset_for_tests()
    assert ("route", "ticket", "launch") == A.STARTS


# --------------------------------------------------------------------------- #
# The receiving computer
# --------------------------------------------------------------------------- #
def test_a_route_from_anyone_but_your_computers_is_refused():
    payload = {"title": "s", "route_start": block(), "plan": A.ROUTE_CARRIED}
    flight, refused = A.receive_carried(payload, None)
    assert flight is None and refused.status_code == 400
    assert json.loads(refused.body)["code"] == "not_placed"
    assert F.list_flights() == []


def test_a_plan_marker_without_its_route_is_refused():
    flight, refused = A.receive_carried(
        {"title": "s", "plan": A.ROUTE_CARRIED}, {"device": "a"}
    )
    assert flight is None and refused.status_code == 400
    assert "none came" in json.loads(refused.body)["error"]


def test_a_route_in_a_shape_it_cannot_read_is_refused():
    bad = dict(block(), v=99)
    flight, refused = A.receive_carried(
        {"title": "s", "route_start": bad, "plan": A.ROUTE_CARRIED}, {"device": "a"}
    )
    assert flight is None and refused.status_code == 400
    assert F.list_flights() == []


def test_the_route_is_armed_before_the_session_and_cancelled_on_a_refusal():
    payload = {
        "title": "s1",
        "route_start": block(seeded=True),
        "plan": A.ROUTE_CARRIED,
    }
    flight, refused = A.receive_carried(payload, {"device": "laptop", "verified": True})
    assert refused is None and flight["session"] == "s1"
    assert "route_start" not in payload and "plan" not in payload
    assert F.for_session("s1")["id"] == flight["id"]
    out = A.finish_carried(flight, JSONResponse({"error": "low"}, status_code=409))
    assert out.status_code == 409
    assert F.get(flight["id"])["state"] == "cancelled"


def test_a_name_with_a_route_waiting_is_taken_so_the_sender_steps_past_it():
    from backend.web.core import send_session as SS

    sender = {"device": "laptop"}
    first, _ = A.receive_carried({"title": "s1", "route_start": block()}, sender)
    assert first is not None
    flight, refused = A.receive_carried({"title": "s1", "route_start": block()}, sender)
    assert flight is None and refused.status_code == 409
    assert SS._title_taken(json.loads(refused.body)["error"])


def test_a_started_session_says_its_route_came_with_it():
    flight, _ = A.receive_carried(
        {"title": "s2", "route_start": block()}, {"device": "a"}
    )
    out = A.finish_carried(flight, JSONResponse({"title": "s2"}, status_code=202))
    body = json.loads(out.body)
    assert body["route"] == {"plan": "p1", "flight": flight["id"], "carried": True}
    assert F.get(flight["id"])["state"] not in F.FINAL


def test_a_local_create_carrying_a_route_is_refused():
    from backend.web.core import session_create as SC

    resp = asyncio.run(
        SC.create_requested({"title": "x", "prompt": "hi", "route_start": block()})
    )
    assert resp.status_code == 400
    assert json.loads(resp.body)["code"] == "not_placed"
    assert F.list_flights() == []
    resp = asyncio.run(
        SC.create_requested({"title": "x", "prompt": "hi", "ticket": {"id": "1"}})
    )
    assert resp.status_code == 400


# --------------------------------------------------------------------------- #
# The route driver: a route handed over is never armed here
# --------------------------------------------------------------------------- #
def _driver(monkeypatch, made_title):
    from backend.web.core import flight_driver as D

    ns = SimpleNamespace(ENGINE=SimpleNamespace(instances={}))
    monkeypatch.setattr(D, "_server", lambda: ns)
    monkeypatch.setattr(D, "wake", lambda: None)
    monkeypatch.setattr(D, "_emit", lambda *a, **k: None)
    monkeypatch.setattr(D, "_repo_root", lambda t: "")
    made = []

    async def make(payload):
        made.append(dict(payload))
        return made_title

    monkeypatch.setattr(D, "_create_session", make)
    return D, made


def test_a_scheduled_route_carries_its_route_and_is_not_flown_here_when_placed(
    monkeypatch, tmp_path
):
    D, made = _driver(monkeypatch, "mini::nightly")
    plan = F.save_plan({"name": "Nightly", "steps": STEPS})
    out = asyncio.run(
        D.start({"plan_id": plan["id"], "by": "schedule", "repo_path": str(tmp_path)})
    )
    assert made[0]["route_start"]["by"] == "schedule"
    assert made[0]["route_start"]["seeded"] is True  # the prompt is its first stop
    assert made[0]["from"] == "schedule"
    assert out["placed"] is True and out["id"] == "" and out["state"] == "placed"
    assert out["session"] == "mini::nightly" and out["device"] == "mini"
    assert F.list_flights() == []  # nothing flies here


def test_a_scheduled_route_that_stays_is_flown_here_as_before(monkeypatch, tmp_path):
    D, made = _driver(monkeypatch, "nightly")
    plan = F.save_plan({"name": "Nightly", "steps": STEPS})
    out = asyncio.run(
        D.start({"plan_id": plan["id"], "by": "schedule", "repo_path": str(tmp_path)})
    )
    assert out["session"] == "nightly" and out["id"]
    assert [f["session"] for f in F.list_flights()] == ["nightly"]


def test_a_persons_route_never_carries_its_route(monkeypatch, tmp_path):
    D, made = _driver(monkeypatch, "mine")
    plan = F.save_plan({"name": "Mine", "steps": STEPS})
    asyncio.run(
        D.start({"plan_id": plan["id"], "by": "user", "repo_path": str(tmp_path)})
    )
    assert "route_start" not in made[0]


# --------------------------------------------------------------------------- #
# The ticket pipeline: placed = write-back here once; not known = start nothing
# --------------------------------------------------------------------------- #
def _runner(monkeypatch, kind, body, outcome=""):
    from backend.ticket_ingestion import session_runner as SR

    calls = {"move": 0, "mirror": [], "asked": []}
    monkeypatch.setattr(SR, "_held_reason", lambda: "memory is low")

    def ask(a):
        calls["asked"].append(a)
        return kind, body

    monkeypatch.setattr(SR, "_ask_placement", ask)
    monkeypatch.setattr(SR, "_branch_here", lambda url, b: False)
    monkeypatch.setattr(SR, "_launch_workdirs", lambda url: [])

    async def move(story, config):
        calls["move"] += 1

    async def mirror(story, config, title=""):
        calls["mirror"].append(title)

    monkeypatch.setattr(SR, "move_started", move)
    monkeypatch.setattr(SR, "mirror_started", mirror)
    monkeypatch.setattr(A, "ticket_outcome", lambda title: outcome)
    runner = SR.SessionRunner.__new__(SR.SessionRunner)
    runner.config = SimpleNamespace()
    monkeypatch.setattr(runner, "_stored_titles", lambda: set(), raising=False)
    monkeypatch.setattr(runner, "_agent_for", lambda s: "claude", raising=False)
    monkeypatch.setattr(runner, "_plan_for", lambda *a: "", raising=False)
    story = SimpleNamespace(
        slug="sc-7-x",
        id="7",
        name="X",
        app_url="https://app.example/7",
        repo_url="https://github.com/acme/api",
        attachments=[],
        provider="shortcut",
    )
    monkeypatch.setattr(SR, "_branch_name_for", lambda s: "feature/sc-7/x")
    monkeypatch.setattr(SR, "source_key_of", lambda s: "shortcut")
    monkeypatch.setattr(SR, "_issue_repo", lambda s: "")
    return SR, runner, story, calls


def test_a_ticket_placed_elsewhere_is_written_back_here_once(monkeypatch):
    SR, runner, story, calls = _runner(
        monkeypatch, "answer", {"placed": True, "title": "mini::sc-7-x"}
    )
    got = asyncio.run(runner._try_elsewhere(story, "Ticket 7"))
    assert got == "feature/sc-7/x"
    assert calls["move"] == 1 and calls["mirror"] == ["mini::sc-7-x"]
    sent = calls["asked"][0]
    assert sent["title"] == "sc-7-x" and sent["attachments"] == 0
    assert "token" not in json.dumps(sent).lower()


def test_a_ticket_not_known_yet_starts_nothing_and_writes_nothing(monkeypatch):
    SR, runner, story, calls = _runner(
        monkeypatch,
        "answer",
        {"placed": False, "unknown": True, "waiting": "Waiting to hear from mac-mini"},
    )
    with pytest.raises(SR.NotLaunched) as err:
        asyncio.run(runner._try_elsewhere(story, "Ticket 7"))
    assert "Waiting to hear from mac-mini" in err.value.reason
    assert calls["move"] == 0 and calls["mirror"] == []


def test_a_ticket_whose_ask_went_unanswered_starts_nothing(monkeypatch):
    SR, runner, story, calls = _runner(monkeypatch, "silent", {}, outcome="")
    with pytest.raises(SR.NotLaunched):
        asyncio.run(runner._try_elsewhere(story, "Ticket 7"))
    assert calls["move"] == 0


def test_an_unanswered_ask_that_did_place_it_is_written_back(monkeypatch):
    SR, runner, story, calls = _runner(
        monkeypatch, "silent", {}, outcome="mini::sc-7-x"
    )
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) == "feature/sc-7/x"
    assert calls["move"] == 1


def test_a_ticket_that_stays_or_no_server_starts_here(monkeypatch):
    SR, runner, story, calls = _runner(
        monkeypatch, "answer", {"placed": False, "reason": "no room elsewhere"}
    )
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) is None
    SR, runner, story, calls = _runner(monkeypatch, "absent", {})
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) is None
    SR, runner, story, calls = _runner(monkeypatch, "error", {}, outcome="")
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) is None
    assert calls["move"] == 0


def test_with_room_here_the_pipeline_asks_nothing(monkeypatch):
    SR, runner, story, calls = _runner(monkeypatch, "answer", {"placed": True})
    monkeypatch.setattr(SR, "_held_reason", lambda: "")
    assert asyncio.run(runner._try_elsewhere(story, "Ticket 7")) is None
    assert calls["asked"] == []
