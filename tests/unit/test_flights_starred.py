"""The route picker's server side (SPEC §7.3, ticket T-040): a plan's
``starred`` + ``order``, ``star_plans`` (the picker's routes in order) and
``needs_you_sentence`` (the preview's one sentence on when a route will
need you), plus their HTTP routes."""

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flights as F

NOW = 1_800_000_000.0

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.delenv("CS_WEB_MODE", raising=False)


#: The 1.0 drawing's "Ship it": works, tests, second opinion, PR, green CI.
SHIP_IT = [
    {"kind": "agent", "title": "Agent works"},
    {"kind": "test", "title": "Run the tests"},
    {"kind": "review", "title": "Second opinion"},
    {"kind": "ship", "title": "Open a PR", "config": {"lane": "pr"}},
    {"kind": "checks", "title": "Wait for green CI"},
]


def saved(name, steps=None, **kw):
    body = {"name": name, "steps": steps or [{"kind": "agent"}]}
    body.update(kw)
    return F.save_plan(body, now=NOW)


# --- starred + order ----------------------------------------------------------
def test_a_plan_is_not_starred_until_it_is_put_in_the_picker():
    p = saved("Ship it", SHIP_IT)
    assert (p["starred"], p["order"]) == (False, 0)
    assert all(b["starred"] is False for b in F.list_plans() if b["builtin"])
    assert F.starred_plans() == []


def test_star_plans_sets_the_picker_in_the_order_given_and_unstars_the_rest():
    a, b, c = saved("Ship it", SHIP_IT), saved("Ticket"), saved("Docs review")
    got = F.star_plans([c["id"], a["id"]], now=NOW + 1)
    assert [(p["name"], p["order"]) for p in got] == [
        ("Docs review", 1),
        ("Ship it", 2),
    ]
    assert F.get_plan(b["id"])["starred"] is False
    # Again, another order: the one left out leaves the picker.
    got = F.star_plans([a["id"], b["id"]], now=NOW + 2)
    assert [(p["name"], p["order"]) for p in got] == [("Ship it", 1), ("Ticket", 2)]
    left = F.get_plan(c["id"])
    assert (left["starred"], left["order"], left["updated"]) == (False, 0, NOW + 2)


def test_a_builtin_can_be_starred_and_resetting_it_takes_it_out():
    got = F.star_plans(["builtin:ticket"], now=NOW)
    assert [p["id"] for p in got] == ["builtin:ticket"]
    F.reset_plan("builtin:ticket")
    assert F.starred_plans() == []


def test_star_plans_refuses_unknown_ids_too_many_and_depth_cuts():
    with pytest.raises(F.FlightError) as e:
        F.star_plans(["p_nobody"])
    assert e.value.status == 404
    ids = [saved("R%d" % i)["id"] for i in range(F.MAX_STARRED + 1)]
    with pytest.raises(F.PlanError) as e:
        F.star_plans(ids)
    assert e.value.field == "ids"
    with pytest.raises(F.PlanError):
        F.star_plans(["builtin:ticket@push"])
    with pytest.raises(F.PlanError):
        F.star_plans("p_x")
    # Nothing was written by a refusal.
    assert F.starred_plans() == []


def test_a_save_without_the_star_keys_keeps_the_route_in_the_picker():
    p = saved("Ship it", SHIP_IT)
    F.star_plans([p["id"]], now=NOW)
    # The older editors send the plan without `starred`/`order`.
    body = {
        k: v for k, v in F.get_plan(p["id"]).items() if k not in ("starred", "order")
    }
    body["name"] = "Ship it now"
    again = F.save_plan(body, now=NOW + 1)
    assert (again["name"], again["starred"], again["order"]) == ("Ship it now", True, 1)
    # One that says so takes it out.
    out = F.save_plan(dict(body, starred=False, order=0), now=NOW + 2)
    assert (out["starred"], out["order"]) == (False, 0)


def test_order_is_held_to_the_digits():
    p = saved("Ship it", SHIP_IT, starred=True, order=42)
    assert (p["starred"], p["order"]) == (True, F.MAX_STARRED)


# --- when it needs you ----------------------------------------------------------
@pytest.mark.parametrize(
    "steps, want",
    [
        (SHIP_IT, "asks you once, at green CI"),
        (
            SHIP_IT + [{"kind": "ship", "config": {"lane": "merge"}}],
            "never asks you unless it fails",
        ),
        (
            [
                {"kind": "agent"},
                {"kind": "test"},
                {
                    "kind": "ship",
                    "title": "Push",
                    "config": {"lane": "push"},
                    "halt": True,
                },
                {"kind": "ship", "config": {"lane": "pr"}},
            ],
            "pauses before Push, as you asked",
        ),
        (
            [
                {"kind": "agent"},
                {
                    "kind": "ship",
                    "title": "Push",
                    "config": {"lane": "push", "ask_first": True},
                },
            ],
            "pauses before Push, as you asked",
        ),
        (
            [{"kind": "agent"}, {"kind": "you", "title": "Look over the guide"}],
            "asks you once, to look over the guide",
        ),
        (
            [{"kind": "agent"}, {"kind": "you", "title": "PR notes check"}],
            "asks you once, to PR notes check",
        ),
        (
            [{"kind": "agent"}, {"kind": "verify", "config": {"who": "agent"}}],
            "never asks you unless it fails",
        ),
        (
            [
                {"kind": "agent"},
                {"kind": "verify", "config": {"who": "both"}},
                {"kind": "ship", "config": {"lane": "pr"}},
                {"kind": "checks"},
            ],
            "asks you twice: to verify and at green CI",
        ),
        (
            [
                {"kind": "you", "title": "Approve the plan"},
                {
                    "kind": "ship",
                    "title": "Push",
                    "config": {"lane": "push"},
                    "halt": True,
                },
                {"kind": "verify", "config": {"who": "you"}},
            ],
            "asks you 3 times: to approve the plan, before Push and to verify",
        ),
        ([], ""),
    ],
)
def test_needs_you_sentence(steps, want):
    assert F.needs_you_sentence(steps) == want
    if steps:
        assert F.needs_you_sentence(saved("R", steps)) == want


def test_the_builtins_each_have_a_sentence():
    for p in F.list_plans():
        assert F.needs_you_sentence(p), p["id"]


# --- HTTP -------------------------------------------------------------------------
def test_the_plan_list_carries_the_sentence_and_the_star():
    p = saved("Ship it", SHIP_IT)
    r = client.post("/api/flights/plans/starred", json={"ids": [p["id"]]})
    assert r.status_code == 200
    assert [(x["name"], x["order"]) for x in r.json()["plans"]] == [("Ship it", 1)]
    got = {x["id"]: x for x in client.get("/api/flights/plans").json()["plans"]}
    assert got[p["id"]]["starred"] is True
    assert got[p["id"]]["needs_you"] == "asks you once, at green CI"
    assert got["builtin:ticket"]["starred"] is False


def test_the_starred_route_refuses_like_the_store():
    r = client.post("/api/flights/plans/starred", json={"ids": ["p_nobody"]})
    assert r.status_code == 404
    r = client.post("/api/flights/plans/starred", json={"ids": "nope"})
    assert r.status_code == 400 and r.json()["field"] == "ids"
