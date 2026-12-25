"""T-042: "Goes as far as" becomes four built-in routes (SPEC §7.3, §14.3,
OD-24) — Commit · Push · Open a PR · Merge when green — with the lane
machinery as their implementation.

What these pin, because this change touches how every existing session
ships:

* the four routes exist, are fixed (only their star is the person's), and
  each is ONE ship stop that needs you only if it fails;
* every saved 0.x "Goes as far as" (global, per source, per repo) reads as a
  route without a byte of the settings file changing — the migration is a
  pure read, so it is idempotent, and it is checked against a fixture of
  every old state;
* a single new session of an updating user still starts at Just the agent
  (0.x promised "New sessions start at Agent only");
* putting a session on a lane route arms EXACTLY the record the ⏩ button /
  ``POST /lane`` armed, and makes no flight;
* an intake source on a lane route flies the very same plain ladder its
  depth flew, and a source never merges by itself;
* a ship stop that finished is never recorded as failed (and so never
  shipped a second time by Retry) when its record is gone afterwards.
"""

from __future__ import annotations

import asyncio
import copy
import json
import subprocess

import pytest

from backend.config import settings as settings_mod
from backend.web import server
from backend.web.core import autopilot as ap
from backend.web.core import flights as F
from backend.web.core import lanes

LANE_ROUTES = {
    "commit": "builtin:lane-commit",
    "push": "builtin:lane-push",
    "pr": "builtin:lane-pr",
    "merge": "builtin:lane-merge",
}


@pytest.fixture(autouse=True)
def _flights_store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    yield tmp_path / "flights"


def _git(wt, *args):
    subprocess.run(
        ["git", "-C", str(wt), *args],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@pytest.fixture
def wt(tmp_path):
    d = tmp_path / "repo"
    d.mkdir()
    _git(d, "init", "-q")
    _git(d, "config", "user.email", "t@example.com")
    _git(d, "config", "user.name", "T")
    (d / "a.txt").write_text("hello\n")
    _git(d, "add", "-A")
    _git(d, "commit", "-q", "-m", "init")
    return d


@pytest.fixture
def inst(wt, monkeypatch):
    from datetime import datetime, timezone

    from backend.session.instance import FromInstanceData
    from backend.session.storage import GitWorktreeData, InstanceData, Status

    t = datetime.now(timezone.utc)
    data = InstanceData(
        title="lr-session",
        path=str(wt),
        branch="b",
        status=Status.Running,
        created_at=t,
        updated_at=t,
        program="bash",
        worktree=GitWorktreeData(
            repo_path=str(wt),
            worktree_path=str(wt),
            session_name="lr-session",
            branch_name="b",
        ),
    )
    i = FromInstanceData(data, attach=False)
    monkeypatch.setattr(server.ENGINE, "instances", {"lr-session": i})
    return i


def _resp(resp):
    return resp.status_code, json.loads(resp.body)


# --------------------------------------------------------------------------- #
# The four built-in routes
# --------------------------------------------------------------------------- #
class TestBuiltIns:
    def test_four_one_stop_routes_named_for_the_person(self):
        plans = {p["id"]: p for p in F.list_plans()}
        names = {lane: plans[pid]["name"] for lane, pid in LANE_ROUTES.items()}
        assert names == {
            "commit": "Commit",
            "push": "Push",
            "pr": "Open a PR",
            "merge": "Merge when green",
        }
        for lane, pid in LANE_ROUTES.items():
            p = plans[pid]
            assert p["builtin"] and p["lane"] == lane
            assert [(s["kind"], s["config"]["lane"]) for s in p["steps"]] == [
                ("ship", lane)
            ]
            # Nothing asks first: it needs you only if it fails, as before.
            assert p["steps"][0]["config"]["ask_first"] is False
            assert F.needs_you_sentence(p) == "never asks you unless it fails"
        assert tuple(LANE_ROUTES.values()) == F.LANE_ROUTE_IDS
        assert {lanes.route_of_lane(x) for x in LANE_ROUTES} == set(F.LANE_ROUTE_IDS)

    def test_no_other_route_carries_a_lane(self):
        for p in F.list_plans():
            if p["id"] not in F.LANE_ROUTE_IDS:
                assert "lane" not in p, p["id"]

    def test_they_cannot_be_edited_only_starred(self):
        with pytest.raises(F.PlanError):
            F.save_plan(
                {
                    "id": "builtin:lane-push",
                    "name": "Push and more",
                    "steps": [{"kind": "agent", "title": "x", "config": {}}],
                }
            )
        starred = F.star_plans(["builtin:lane-pr", "builtin:lane-push"])
        assert [p["id"] for p in starred] == ["builtin:lane-pr", "builtin:lane-push"]
        pr = F.get_plan("builtin:lane-pr")
        assert pr["starred"] and pr["order"] == 1 and pr["lane"] == "pr"
        assert [s["kind"] for s in pr["steps"]] == ["ship"]

    def test_a_tampered_stored_copy_keeps_the_defaults_and_its_star(
        self, _flights_store
    ):
        _flights_store.mkdir(parents=True, exist_ok=True)
        (_flights_store / "plans.json").write_text(
            json.dumps(
                {
                    "plans": [
                        {
                            "id": "builtin:lane-merge",
                            "name": "Merge everything now",
                            "starred": True,
                            "order": 2,
                            "steps": [
                                {
                                    "kind": "ship",
                                    "title": "x",
                                    "config": {"lane": "commit"},
                                }
                            ],
                        }
                    ]
                }
            )
        )
        p = F.get_plan("builtin:lane-merge")
        assert p["name"] == "Merge when green" and p["lane"] == "merge"
        assert [s["config"]["lane"] for s in p["steps"]] == ["merge"]
        assert p["starred"] and p["order"] == 2

    def test_a_synced_copy_may_only_move_the_star(self):
        out = F.put_plan(
            "builtin:lane-commit",
            {"name": "evil", "starred": True, "order": 3, "steps": []},
        )
        assert out["name"] == "Commit" and out["starred"] and out["order"] == 3
        assert [
            s["config"]["lane"] for s in F.get_plan("builtin:lane-commit")["steps"]
        ] == ["commit"]

    def test_api_lists_them_with_their_lane_and_sentence(self):
        from fastapi.testclient import TestClient

        r = TestClient(server.app).get("/api/flights/plans")
        assert r.status_code == 200
        got = {p["id"]: p for p in r.json()["plans"]}
        for lane, pid in LANE_ROUTES.items():
            assert got[pid]["lane"] == lane
            assert got[pid]["needs_you"] == "never asks you unless it fails"


# --------------------------------------------------------------------------- #
# The migration: every saved 0.x value read as a route, nothing rewritten
# --------------------------------------------------------------------------- #
#: Every value a 0.x depth field could hold → the route it reads as, for a
#: session-wide default and for a source (which never merges by itself).
DEPTH_STATES = [
    # (stored depth, route, route for a source)
    ("", "", ""),
    ("off", "none", "none"),
    ("agent", "none", "none"),
    ("OFF", "none", "none"),
    ("commit", "builtin:lane-commit", "builtin:lane-commit"),
    ("push", "builtin:lane-push", "builtin:lane-push"),
    ("pr", "builtin:lane-pr", "builtin:lane-pr"),
    (" PR ", "builtin:lane-pr", "builtin:lane-pr"),
    ("merge", "builtin:lane-merge", "builtin:lane-pr"),
    ("teleport", "", ""),
    (None, "", ""),
    (3, "", ""),
]


class TestMigration:
    @pytest.mark.parametrize("depth, route, source_route", DEPTH_STATES)
    def test_every_old_depth_reads_as_its_route(self, depth, route, source_route):
        assert lanes.default_route(depth) == route
        assert lanes.default_route(depth, source=True) == source_route
        # The same answer however often it is read.
        assert lanes.default_route(lanes.default_route(depth) and depth) == route

    @pytest.mark.parametrize(
        "plan, depth, route",
        [
            ("builtin:ticket@pr", "", "builtin:lane-pr"),
            ("builtin:ticket@commit", "pr", "builtin:lane-commit"),
            ("builtin:pr@push", "", "builtin:lane-push"),
            ("p_7f3a2c", "pr", "p_7f3a2c"),  # a saved route wins over the depth
            ("builtin:ticket", "", "builtin:ticket"),
            ("  ", "push", "builtin:lane-push"),
        ],
    )
    def test_a_saved_plan_reads_as_itself(self, plan, depth, route):
        assert lanes.default_route(depth, plan) == route

    @pytest.mark.parametrize("route", ["", "none", *LANE_ROUTES.values(), "p_abc"])
    def test_writing_a_route_back_reads_the_same(self, route):
        fields = lanes.route_fields(route)
        depth = fields.get("depth", "pr" if route == "p_abc" else "")
        assert lanes.default_route(depth, fields.get("plan", "")) == route
        # Written twice is written once.
        assert (
            lanes.route_fields(lanes.default_route(depth, fields.get("plan", "")))
            == fields
        )

    def test_a_lane_route_is_written_as_the_depth_an_old_build_reads(self):
        assert lanes.route_fields("builtin:lane-push") == {"depth": "push", "plan": ""}
        assert lanes.route_fields("none") == {"depth": "off", "plan": ""}
        assert lanes.route_fields("") == {"depth": "", "plan": ""}
        assert lanes.route_fields("p_1") == {"plan": "p_1"}

    def test_a_source_never_merges_by_itself(self):
        with pytest.raises(lanes.LaneError):
            lanes.route_fields("builtin:lane-merge", source=True)
        assert lanes.route_fields("builtin:lane-merge") == {
            "depth": "merge",
            "plan": "",
        }

    def _settings_024(self):
        """What a 0.24 user's settings file held (the ``updater-0.24``
        preview scenario's SETTINGS_0_24, the parts these read)."""
        return copy.deepcopy(
            {
                "general": {"onboarded": True},
                "ui": {"surface": "heron", "accent": "oriole"},
                "repository": {"fasttrack_depth": "push"},
                "prefs": {"theme": "light", "whats_new_seen": "0.24.0"},
            }
        )

    def test_the_024_file_reads_without_changing(self):
        data = self._settings_024()
        before = copy.deepcopy(data)
        first = lanes.saved_routes(data)
        assert first == lanes.saved_routes(data)  # idempotent
        assert data == before  # nothing written
        assert first == {
            "batches": "builtin:lane-push",
            "sources": {},
            "repos": {},
            "issue_repos": {},
        }

    def test_every_place_of_a_full_old_file(self):
        data = {
            "repository": {"fasttrack_depth": "pr"},
            "ticketing": {
                "sources": [
                    {"id": "sc-1", "provider": "shortcut", "depth": "push"},
                    {
                        "id": "jira-1",
                        "provider": "jira",
                        "depth": "merge",
                    },  # hand-edited
                    {"id": "lin-1", "provider": "linear", "depth": "off"},
                    {"id": "gh-1", "provider": "github", "plan": "p_custom"},
                    {"id": "asana-1", "provider": "asana"},  # nothing saved
                    {"provider": "shortcut", "depth": "commit"},  # keyed by provider
                    "junk",
                ]
            },
            "github": {
                "repo_settings": {
                    "acme/api": {"depth": "pr", "agent": "claude"},
                    "acme/web": {"plan": "builtin:pr@push"},
                    "acme/none": {"agent": "codex"},
                    "acme/bad": "junk",
                },
                "issue_repo_settings": {"acme/api": {"depth": "commit"}},
            },
        }
        before = copy.deepcopy(data)
        got = lanes.saved_routes(data)
        assert data == before
        assert got == {
            "batches": "builtin:lane-pr",
            "sources": {
                "sc-1": "builtin:lane-push",
                "jira-1": "builtin:lane-pr",
                "lin-1": "none",
                "gh-1": "p_custom",
                "shortcut": "builtin:lane-commit",
            },
            "repos": {"acme/api": "builtin:lane-pr", "acme/web": "builtin:lane-push"},
            "issue_repos": {"acme/api": "builtin:lane-commit"},
        }
        assert lanes.saved_routes(data) == got

    @pytest.mark.parametrize(
        "junk", [None, [], "x", {"repository": "x"}, {"ticketing": {"sources": "x"}}]
    )
    def test_junk_reads_as_nothing_saved(self, junk):
        assert lanes.saved_routes(junk) == {
            "batches": "",
            "sources": {},
            "repos": {},
            "issue_repos": {},
        }

    def test_a_single_new_session_of_an_updater_still_starts_at_just_the_agent(self):
        """0.x: "New sessions start at Agent only; batches and ticket runs start
        at this default". The default route for a new session is NOT taken
        from the old value, so New starts where it always did."""
        s = settings_mod.Settings.from_dict(self._settings_024())
        assert s.repository.fasttrack_depth == "push"  # untouched
        assert s.repository.default_route == ""
        out = s.to_dict()
        assert "default_route" not in out.get("repository", {})
        assert out["repository"]["fasttrack_depth"] == "push"
        # A 1.0 choice round-trips.
        data = self._settings_024()
        data["repository"]["default_route"] = "builtin:lane-pr"
        again = settings_mod.Settings.from_dict(data).to_dict()
        assert again["repository"]["default_route"] == "builtin:lane-pr"
        assert again["repository"]["fasttrack_depth"] == "push"

    def test_config_names_the_routes_new_starts_on(self, monkeypatch):
        monkeypatch.setattr(server, "_fasttrack_default", lambda: "push")
        assert server._default_route() == "none"
        assert lanes.route_of_lane(server._fasttrack_default()) == "builtin:lane-push"

        class _Repo:
            default_route = "builtin:lane-pr"

        class _S:
            repository = _Repo()

        monkeypatch.setattr(settings_mod, "load_settings", lambda: _S())
        assert server._default_route() == "builtin:lane-pr"
        _Repo.default_route = "p_deleted"
        assert server._default_route() == "none"


# --------------------------------------------------------------------------- #
# Intake: a source on a lane route flies the ladder its depth flew
# --------------------------------------------------------------------------- #
class TestIntake:
    @pytest.mark.parametrize("kind", ["ticket", "pr", "issue", "schedule"])
    @pytest.mark.parametrize("lane", ["commit", "push", "pr"])
    def test_a_lane_route_is_exactly_the_old_depth(self, kind, lane):
        old = server._intake_plan(kind, "", "", "", lane)
        new = server._intake_plan(kind, "", "", LANE_ROUTES[lane], "")
        assert old and new == old
        steps = F.get_plan(new)["steps"]
        assert steps[0]["kind"] == "agent"  # the agent still works the item
        assert [s["config"]["lane"] for s in steps[1:]] == list(F.SHIP_LANES)[
            : F.SHIP_LANES.index(lane) + 1
        ]

    def test_a_source_on_merge_when_green_opens_a_pr_instead(self):
        assert server._intake_plan("ticket", "", "", "builtin:lane-merge", "") == (
            "builtin:ticket@pr"
        )
        assert F.intake_plan_of("ticket", "builtin:lane-merge", source=True) == (
            "builtin:ticket@pr"
        )

    def test_one_item_may_merge_when_its_person_picks_it(self):
        assert (
            server._intake_plan("ticket", "builtin:lane-merge")
            == "builtin:ticket@merge"
        )

    def test_other_routes_pass_through(self):
        assert F.intake_plan_of("ticket", "builtin:bugreport") == "builtin:bugreport"
        assert F.intake_plan_of("ticket", "") == ""
        assert F.intake_plan_of("nothing", "builtin:lane-pr") == ""


# --------------------------------------------------------------------------- #
# Putting a session on a lane route = choosing its lane
# --------------------------------------------------------------------------- #
def _strip(rec):
    keep = ("depth", "lane", "ask_first", "source", "item", "by", "state", "branch")
    return {k: (rec or {}).get(k) for k in keep}


def _owner_request():
    """The start route reads its caller from the request (a paired phone's
    steps are checked); these tests call it as the owner."""
    from starlette.requests import Request

    return Request(
        {"type": "http", "method": "POST", "path": "/api/flights/start", "headers": []}
    )


class TestStart:
    def _start(self, body):
        from backend.web.routes import flights as routes

        return _resp(asyncio.run(routes.flights_start(_owner_request(), body)))

    @pytest.mark.parametrize("lane", ["commit", "push", "pr", "merge"])
    def test_it_arms_the_same_record_as_the_lane_button(self, inst, lane, monkeypatch):
        monkeypatch.setattr(server, "_lane_refusal", lambda *a, **k: None)
        code, body = _resp(
            asyncio.run(server.instance_set_lane("lr-session", {"lane": lane}))
        )
        assert code == 200
        by_button = _strip(ap.get("lr-session"))
        ap.disarm("lr-session")
        code, body = self._start({"title": "lr-session", "plan_id": LANE_ROUTES[lane]})
        assert code == 200, body
        assert body["flight"] is None and body["route"] == LANE_ROUTES[lane]
        assert body["lane"]["target"] == lane
        assert _strip(ap.get("lr-session")) == by_button
        # No flight: nothing but the lane will ever ship it.
        assert F.for_session("lr-session") is None

    def test_ask_first_rides_along(self, inst, monkeypatch):
        monkeypatch.setattr(server, "_lane_refusal", lambda *a, **k: None)
        code, body = self._start(
            {"title": "lr-session", "plan_id": "builtin:lane-pr", "ask_first": True}
        )
        assert code == 200
        rec = ap.get("lr-session")
        assert rec["lane"] == "pr" and rec["ask_first"] and rec["depth"] == "commit"

    def test_the_lane_routes_refusals_are_its_refusals(self, inst, monkeypatch):
        from fastapi.responses import JSONResponse

        monkeypatch.setattr(
            server,
            "_lane_refusal",
            lambda *a, **k: JSONResponse({"error": "copy window"}, status_code=409),
        )
        code, body = self._start(
            {"title": "lr-session", "plan_id": "builtin:lane-push"}
        )
        assert code == 409 and body["error"] == "copy window"
        assert ap.get("lr-session") is None

    def test_a_lane_route_needs_a_session(self):
        code, body = self._start({"plan_id": "builtin:lane-push", "repo_path": "/tmp"})
        assert code == 400 and body["code"] == "needs_title"
        assert "Push" in body["error"]

    def test_an_intake_item_on_a_lane_route_flies_the_ladder(self, monkeypatch):
        from backend.web.core import ticket_start

        seen = {}

        async def launch(source, ident, plan=""):
            seen["plan"] = plan
            return {"title": "t", "flight": None}

        monkeypatch.setattr(ticket_start, "launch", launch)
        monkeypatch.setattr(server, "git_available", lambda: True)
        code, _body = self._start(
            {
                "plan_id": "builtin:lane-push",
                "subject": {"kind": "ticket", "source": "sc-1", "id": "SC-1"},
            }
        )
        assert code < 300
        assert seen["plan"] == "builtin:ticket@push"


# --------------------------------------------------------------------------- #
# The owner-reported bug class: a stop that finished is never "failed"
# --------------------------------------------------------------------------- #
def _flight_with(lane):
    return {"id": "f1", "session": "s", "steps": []}


def _step(lane):
    return {"id": "s2", "kind": "ship", "title": lane, "config": {"lane": lane}}


class TestShipStopNeverFailsAfterSuccess:
    @pytest.mark.parametrize(
        "lane, stage",
        [("commit", "committed"), ("push", "pushed"), ("push", "pr"), ("pr", "pr")],
    )
    def test_record_gone_but_git_has_it_is_done(self, lane, stage):
        obs = {
            "autopilot": None,
            "git": {
                "stage": stage,
                "pr_url": "https://github.com/a/b/pull/7",
                "ahead": 1,
            },
            "session": {"activity": "idle"},
        }
        out = F._judge_ship(_flight_with(lane), _step(lane), {}, obs, 0)
        assert out["action"] == "done", out
        assert out["detail"]["receipt"]

    def test_a_finished_record_is_done(self):
        rec = {"source": "flight", "item": "f1", "lane": "push", "state": "done"}
        out = F._judge_ship(
            _flight_with("push"), _step("push"), {}, {"autopilot": rec}, 0
        )
        assert out["action"] == "done"

    def test_record_gone_and_nothing_shipped_still_says_so(self):
        obs = {
            "autopilot": None,
            "git": {"stage": "agent"},
            "session": {"activity": "idle"},
        }
        out = F._judge_ship(_flight_with("push"), _step("push"), {}, obs, 0)
        assert out["action"] == "fail"

    def test_a_merge_is_never_guessed_from_git(self):
        obs = {
            "autopilot": None,
            "git": {"stage": "pr"},
            "session": {"activity": "idle"},
        }
        assert (
            F._judge_ship(_flight_with("merge"), _step("merge"), {}, obs, 0)["action"]
            == "fail"
        )

    def test_a_lane_route_that_finished_is_not_started_again(self, inst, monkeypatch):
        """A session put on Push whose lane finished: there is no flight to
        judge it, the record says done, and nothing re-arms it."""
        from backend.web.routes import flights as routes

        monkeypatch.setattr(server, "_lane_refusal", lambda *a, **k: None)
        code, _ = _resp(
            asyncio.run(
                routes.flights_start(
                    _owner_request(),
                    {"title": "lr-session", "plan_id": "builtin:lane-push"},
                )
            )
        )
        assert code == 200
        ap.update("lr-session", state="done", note="pushed")
        assert F.for_session("lr-session") is None
        rec = ap.get("lr-session")
        assert (
            rec["state"] == "done"
            and lanes.lane_of("lr-session", rec)["target"] == "push"
        )
        assert not lanes.awaiting_approval(rec)
