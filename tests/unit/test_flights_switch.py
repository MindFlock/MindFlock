"""Switching a running session's route (SPEC §7.5): ``POST
/api/flights/switch`` — the route it is on stops where it is, the new one
starts on the same session after its Agent stop (or at ``start_at``), and
the answer's ``undo`` body flies the old route again at the same stop.
Temp stores and fakes only."""

from __future__ import annotations

import pytest

from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core import lanes as L
from tests.unit.test_flights_resume_surface import api  # noqa: F401 — fixture

SHIP_IT = [
    {"kind": "agent", "title": "Agent works"},
    {"kind": "notify", "title": "Tell the team", "config": {"text": "hi"}},
    {"kind": "notify", "title": "Run the tests", "config": {"text": "go"}},
    {"kind": "wait", "title": "Breathe", "config": {"minutes": 1}},
    {"kind": "you", "title": "Approve", "config": {"text": "ok?"}},
]
DOCS = [
    {"kind": "agent", "title": "Agent works"},
    {"kind": "notify", "title": "Read the docs", "config": {"text": "read"}},
    {"kind": "you", "title": "Looks right?", "config": {"text": "ok?"}},
]


def _plans():
    ship = F.save_plan({"name": "Ship it", "steps": [dict(s) for s in SHIP_IT]})
    docs = F.save_plan({"name": "Docs review", "steps": [dict(s) for s in DOCS]})
    return ship, docs


def _on_ship_it(ship, at=2):
    """sess on Ship it, its first ``at`` stops done, stop ``at`` running."""
    f = F.take_off(ship, session="sess", repo_root="/repo", branch="b", attach=True)

    def fn(x):
        for s in x["steps"][:at]:
            x["step_states"][s["id"]]["state"] = "done"
        x["steps"] and x["step_states"][x["steps"][at]["id"]].update(state="running")
        x["cursor"] = at

    return F.mutate(f["id"], fn)


def _cur(f):
    return f["steps"][f["cursor"]]


def test_switch_stops_the_route_and_starts_the_new_one_after_the_agent(api):
    ship, docs = _plans()
    old = _on_ship_it(ship)
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]})
    assert r.status_code == 202, r.text
    out = r.json()
    assert out["from"] == old["id"]
    assert out["kept"] == 2
    assert out["route"] == docs["id"]
    assert out["undo"] == {"title": "sess", "back_to": old["id"], "lane": "leave"}
    new = out["flight"]
    assert new["plan_id"] == docs["id"] and new["session"] == "sess"
    # The agent's work so far is the Agent stop: it starts at the next one.
    assert _cur(new)["title"] == "Read the docs"
    gone = F.get(old["id"])
    assert gone["state"] == "cancelled"
    assert F.for_session("sess")["id"] == new["id"]


def test_undo_flies_the_old_route_again_at_the_same_stop(api):
    ship, docs = _plans()
    old = _on_ship_it(ship)
    undo = api.post(
        "/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]}
    ).json()["undo"]
    r = api.post("/api/flights/switch", json=undo)
    assert r.status_code == 202, r.text
    back = r.json()["flight"]
    assert back["plan_id"] == ship["id"]
    assert _cur(back)["id"] == _cur(old)["id"] == "s3"
    assert _cur(back)["title"] == "Run the tests"
    assert F.for_session("sess")["id"] == back["id"]
    # A second Undo changes nothing.
    again = api.post(
        "/api/flights/switch",
        json={"title": "sess", "back_to": back["id"], "lane": "leave"},
    )
    assert again.status_code == 202 and again.json()["flight"]["id"] == back["id"]


def test_start_at_picks_another_stop(api):
    ship, docs = _plans()
    _on_ship_it(ship)
    r = api.post(
        "/api/flights/switch",
        json={"title": "sess", "plan_id": docs["id"], "start_at": "s3"},
    )
    assert r.status_code == 202, r.text
    assert _cur(r.json()["flight"])["title"] == "Looks right?"


def test_start_at_another_stop_of_the_same_route(api):
    ship, _docs = _plans()
    old = _on_ship_it(ship)
    r = api.post(
        "/api/flights/switch",
        json={"title": "sess", "plan_id": ship["id"], "start_at": "s5"},
    )
    assert r.status_code == 202, r.text
    assert r.json()["from"] == old["id"]
    assert _cur(r.json()["flight"])["title"] == "Approve"


def test_refusals_change_nothing(api):
    ship, docs = _plans()
    old = _on_ship_it(ship)
    cases = [
        ({"plan_id": docs["id"]}, 400, "needs_title"),
        ({"title": "nope", "plan_id": docs["id"]}, 404, "unknown_session"),
        ({"title": "sess"}, 400, "needs_plan"),
        ({"title": "sess", "plan_id": "p_nope"}, 404, "unknown_plan"),
        (
            {"title": "sess", "plan_id": docs["id"], "start_at": "s9"},
            400,
            "unknown_step",
        ),
        ({"title": "sess", "plan_id": ship["id"]}, 409, "same_route"),
        ({"title": "sess", "back_to": "f_nope"}, 404, "unknown_flight"),
    ]
    for body, status, word in cases:
        r = api.post("/api/flights/switch", json=body)
        assert (r.status_code, r.json()["error"]) == (status, word), body
    assert F.get(old["id"])["state"] == old["state"]
    assert F.for_session("sess")["id"] == old["id"]


def test_back_to_a_route_of_another_session_is_refused(api, monkeypatch):
    from backend.web import server

    ship, _docs = _plans()
    monkeypatch.setitem(
        server.ENGINE.instances, "other", server.ENGINE.instances["sess"]
    )
    theirs = F.take_off(
        ship, session="other", repo_root="/repo", branch="b", attach=True
    )
    r = api.post("/api/flights/switch", json={"title": "sess", "back_to": theirs["id"]})
    assert (r.status_code, r.json()["error"]) == (409, "not_yours")


def test_just_the_agent_takes_it_off_and_undo_puts_it_back(api):
    ship, _docs = _plans()
    old = _on_ship_it(ship)
    out = api.post(
        "/api/flights/switch", json={"title": "sess", "plan_id": "none"}
    ).json()
    assert out["flight"] is None and out["from"] == old["id"] and out["route"] == "none"
    assert F.for_session("sess") is None
    back = api.post("/api/flights/switch", json=out["undo"]).json()["flight"]
    assert back["plan_id"] == ship["id"] and _cur(back)["id"] == "s3"


def test_put_on_a_route_from_none_and_undo_takes_it_off(api):
    _ship, docs = _plans()
    out = api.post(
        "/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]}
    ).json()
    assert (
        out["from"] == ""
        and out["kept"] == 0
        and out["flight"]["plan_id"] == docs["id"]
    )
    r = api.post("/api/flights/switch", json=out["undo"])
    assert r.status_code == 202 and r.json()["flight"] is None
    assert F.for_session("sess") is None
    # Off a route, Just the agent is where it is already.
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": "none"})
    assert (r.status_code, r.json()["error"]) == (409, "same_route")


def test_a_start_that_refuses_puts_the_old_route_back(api, monkeypatch):
    ship, docs = _plans()
    old = _on_ship_it(ship)

    async def refuse(body, absorbed=None):
        raise F.FlightError("no_repo", 409, "no repository")

    monkeypatch.setattr(D, "start", refuse)
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]})
    assert (r.status_code, r.json()["error"]) == (409, "no_repo")
    now = F.for_session("sess")
    assert now["plan_id"] == ship["id"] and _cur(now)["id"] == "s3"
    assert F.get(old["id"])["state"] == "cancelled"


def test_a_lane_is_disarmed_by_a_switch_and_armed_again_by_undo(api, monkeypatch):
    _ship, docs = _plans()
    lanes = {"sess": "pr"}
    monkeypatch.setattr(
        L,
        "lane_dto",
        lambda t: {"target": lanes[t]} if lanes.get(t, "leave") != "leave" else None,
    )

    def set_lane(t, lane, ask_first=False, **kw):
        lanes[t] = lane

    monkeypatch.setattr(L, "set_lane", set_lane)
    out = api.post(
        "/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]}
    ).json()
    assert out["undo"]["lane"] == "pr" and lanes["sess"] == "leave"
    assert api.post("/api/flights/switch", json=out["undo"]).status_code == 202
    assert lanes["sess"] == "pr" and F.for_session("sess") is None


@pytest.mark.parametrize("route", ["builtin:lane-commit", "builtin:lane-pr"])
def test_a_lane_route_arms_the_lane_through_its_own_route(api, monkeypatch, route):
    ship, _docs = _plans()
    old = _on_ship_it(ship)
    seen = {}

    async def start_route(body):
        seen.update(body)
        return 200, {"ok": True, "flight": None, "route": body["plan_id"]}

    monkeypatch.setattr(L, "start_route", start_route)
    out = api.post(
        "/api/flights/switch", json={"title": "sess", "plan_id": route}
    ).json()
    assert seen["title"] == "sess" and seen["plan_id"] == route
    assert out["flight"] is None and out["route"] == route and out["from"] == old["id"]
    assert F.get(old["id"])["state"] == "cancelled"


# ---- Settings › Experimental "Picked routes wait for Run" (T-184) ---------------


def _wait_run(monkeypatch, on: bool):
    from backend.web.core import experimental

    monkeypatch.setattr(
        experimental, "is_on", lambda eid: on and eid == "wait-run", raising=True
    )


def test_a_picked_route_starts_at_once_while_wait_for_run_is_off(api, monkeypatch):
    _wait_run(monkeypatch, False)
    _ship, docs = _plans()
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]})
    assert r.status_code == 202, r.text
    f = r.json()["flight"]
    assert f["state"] == "running" and f["start_on"] == "now"


def test_a_picked_route_waits_for_run_while_the_switch_is_on(api, monkeypatch):
    _wait_run(monkeypatch, True)
    ship, docs = _plans()
    old = _on_ship_it(ship)
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]})
    assert r.status_code == 202, r.text
    f = r.json()["flight"]
    # Built and waiting on its session: nothing ran, Run takes it off.
    assert f["state"] == "ready" and f["start_on"] == "run"
    assert F.get(old["id"])["state"] == "cancelled"
    took = api.post("/api/flights/%s/run" % f["id"], json={})
    assert took.status_code in (200, 202), took.text
    assert F.get(f["id"])["state"] == "running"


def test_picked_is_the_servers_call_on_every_start(monkeypatch):
    _wait_run(monkeypatch, False)
    assert F.normalize_start_on("picked") == "now"
    _wait_run(monkeypatch, True)
    assert F.normalize_start_on("picked") == "run"
    # Never stored: a flight's own start_on stays one of START_ON.
    assert "picked" not in F.START_ON
    # The other values are as they were.
    assert F.normalize_start_on(None) == "now"
    assert F.normalize_start_on("prompt") == "prompt"
    with pytest.raises(F.FlightError):
        F.normalize_start_on("later")


def test_a_switch_publishes_the_session_row_before_it_answers(api, monkeypatch):
    """Judge 3, D8: the tile read the session's row from the 4 s tick's
    snapshot and still said "Put on a route" for 10 s after the switch. The
    switch now republishes that one row before it answers."""
    from backend.web import server

    seen = []
    monkeypatch.setattr(server, "_republish_session", lambda title: seen.append(title))
    ship, docs = _plans()
    _on_ship_it(ship)
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": docs["id"]})
    assert r.status_code == 202, r.text
    assert seen == ["sess"]
    r = api.post("/api/flights/switch", json={"title": "sess", "plan_id": "none"})
    assert r.status_code == 202, r.text
    assert seen == ["sess", "sess"]
