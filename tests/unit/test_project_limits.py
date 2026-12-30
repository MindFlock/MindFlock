"""How far a project's work goes without asking (``core.project_limits``),
judged on real routes (``flights.take_off`` / ``next_action``) through the
driver's one stop-for-the-person call (``flight_driver._project_limit``).
All sessions, names and commands invented."""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flight_driver as FD
from backend.web.core import flights as F
from backend.web.core import project_limits as L
from backend.web.core import projects as P
from tests.unit.test_projects_store import row

NOW = time.time()
TITLE = "csv-worker"
REPO = "/work/acme-app"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    box: list = [row("l1", TITLE, git_repo=REPO)]
    items: dict = {}
    flights: dict = {}
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: dict(items))
    monkeypatch.setattr(P, "_flight", lambda fid: flights.get(fid))
    monkeypatch.setattr(FD, "wake", lambda: None)
    ran: list = []
    outcome = {"check": True, "rollback": True}

    def run(command, cwd):
        ran.append(command)
        ok = outcome["rollback"] if "rollback" in command else outcome["check"]
        return ok, "said %s" % ("yes" if ok else "no")

    monkeypatch.setattr(L, "run_command", run)
    # Verify's production answer per repository, and the live stop's view of
    # the route's work (``flight_kinds.live.state_of``).
    place = {"kind": "runs"}
    live = {"id": "w1", "stage": "deploying", "kind": "runs"}
    monkeypatch.setattr(P, "live_kind", lambda where: place["kind"], raising=False)
    monkeypatch.setattr(L, "live_state", lambda flight: dict(live), raising=False)

    class Env:
        pass

    e = Env()
    e.rows, e.items, e.flights, e.ran, e.outcome = box, items, flights, ran, outcome
    e.place, e.live = place, live
    return e


def project(**limit):
    pid = P.make(name="Invoice export", sessions=["l1"])
    if limit:
        P.set_limit(pid, limit)
    return pid


def step(kind, sid, **config):
    return {"id": sid, "kind": kind, "config": config, "on_fail": "halt"}


REVIEWED = [step("review", "r1"), step("checks", "c1")]


def route(env, *steps, at, done=()):
    """A real flight of ``steps`` for the session, its cursor at ``at``, the
    steps named in ``done`` finished."""
    plan = F.save_plan({"name": "R", "steps": list(steps)}, now=NOW)
    f = F.take_off(plan, session=TITLE, now=NOW)
    ids = [s["id"] for s in f["steps"]]
    for sid in done:
        f["step_states"][sid]["state"] = "done"
    f["cursor"] = ids.index(at)
    for sid in ids[ids.index(at) :]:
        f["step_states"][sid]["state"] = "pending"
        f["step_states"][sid]["detail"] = {}
    f["state"] = "running"
    env.flights[f["id"]] = f
    return f


def verdict(f, obs=None):
    """What the driver does at the stop: the planner's verdict, then the
    project's limit."""
    sess = {"present": True, "status": "running", "activity": "idle"}
    a = F.next_action(f, dict({"session": sess}, **(obs or {})), NOW)
    return FD._project_limit(f, a, NOW)


def merge_route(env, done=("r1", "c1")):
    return route(
        env,
        *REVIEWED,
        step("ship", "m1", lane="merge"),
        step("live", "v1"),
        at="m1",
        done=done,
    )


def live_route(env):
    return route(
        env,
        *REVIEWED,
        step("ship", "m1", lane="merge"),
        step("live", "v1"),
        at="v1",
        done=("r1", "c1", "m1"),
    )


def clean_merges(env, n, check="passed"):
    """``n`` merged sessions in the project, each checked live."""
    pid = next(iter(P.projects()))
    for i in range(n):
        lid = "m%d" % i
        env.rows.append(row(lid, "merged-%d" % i, git_repo=REPO))
        env.items[lid] = {
            "merged_at": NOW - (n - i) * 3600,
            "check": {"state": check, "at": NOW - (n - i) * 3600 + 60},
        }
        P.move(pid, lid, pid)
    return pid


# --- a session outside every project -----------------------------------------------


def test_a_route_outside_every_project_is_untouched(env):
    f = merge_route(env)
    a = verdict(f)
    assert a["action"] == "run"
    assert P._load()["routes"] == {}


# --- No level chosen (every project's start): exactly as before ---------------------


def test_a_project_with_no_limit_stored_leaves_its_routes_as_they_were(env):
    """An update never makes a route stop where it did not: no hold at the
    merge, no new card, nothing recorded; the line says so in words."""
    pid = project()
    f = merge_route(env, done=())  # not even reviewed: the route decides
    assert verdict(f)["action"] == "run"
    assert P._load()["routes"] == {}
    page = P.project_view(pid)
    assert page["limit"]["held"] == [] and page["state"]["word"] != "you"
    assert P._held_card(P._load(), "l1") is None
    lim = page["limit"]
    assert lim["to"] == "" and lim["label"] == "As each route says"
    assert lim["says"].startswith("Each route stops where its own steps say")
    assert [o["to"] for o in lim["options"]] == ["", "ask", "merge", "all"]


def test_with_no_limit_a_routes_own_question_and_live_stop_are_untouched(env):
    project()
    ask = route(
        env,
        step("you", "y1", text="Press Done to merge"),
        step("ship", "m1", lane="merge"),
        at="y1",
    )
    assert verdict(ask)["action"] == "you"
    ask["cursor"] = 1
    ask["step_states"]["y1"]["state"] = "done"
    assert verdict(ask)["action"] == "run"
    assert P._load()["routes"] == {}


def test_with_no_limit_the_live_stop_runs_as_before(env):
    project()
    env.live.update(id="w1", stage="done", kind="")  # it would skip itself
    assert verdict(live_route(env))["action"] == "run"
    assert P._load()["routes"] == {}


def test_a_project_stored_before_limits_reads_as_unset(env):
    pid = project()
    P.sync_delete("%s~limit" % pid)
    assert P.projects()[pid]["limit"]["to"] == ""
    assert verdict(merge_route(env))["action"] == "run"
    # Choosing "As each route says" again is allowed.
    P.set_limit(pid, {"to": "ask"})
    P.set_limit(pid, {"to": ""})
    assert P.project_view(pid)["limit"]["to"] == ""


# --- Ask before each merge ----------------------------------------------------------


def test_ask_before_each_merge_holds_the_merge(env):
    pid = project(to="ask")
    assert P.project_view(pid)["limit"]["to"] == "ask"
    f = merge_route(env)
    a = verdict(f)
    assert a["action"] == "wait"
    assert a["note"].startswith(
        "waits for your go: Invoice export asks you before each merge"
    )
    page = P.project_view(pid)
    assert [h["what"] for h in page["limit"]["held"]] == ["before merging"]
    # A held route is the person's move: the project waits on them.
    assert page["state"]["word"] == "you"
    assert page["estimate"]["kind"] == "no_finish"


def test_ask_stops_only_at_the_merge(env):
    project(to="ask")
    # The push before the merge, and the live stop after it, are not merges.
    push = route(
        env, step("ship", "p1", lane="push"), step("ship", "m1", lane="merge"), at="p1"
    )
    assert verdict(push)["action"] == "run"


def test_go_ahead_lets_that_one_merge_through(env):
    pid = project(to="ask")
    f = merge_route(env)
    verdict(f)
    key = "%s:m1" % f["id"]
    P.go_ahead(pid, key)
    assert verdict(f)["action"] == "run"
    assert P.route_entry(key)["state"] == "go"
    with pytest.raises(P.ProjectError) as err:
        P.go_ahead(pid, key)
    assert err.value.code == "not_held"


def test_the_persons_own_approve_step_is_their_go(env):
    project(to="ask")
    f = route(
        env,
        *REVIEWED,
        step("you", "y1", text="Press Done to merge"),
        step("ship", "m1", lane="merge"),
        at="m1",
        done=("r1", "c1", "y1"),
    )
    assert verdict(f)["action"] == "run"


def test_under_ask_the_routes_own_approve_question_stands(env):
    project(to="ask")
    f = route(
        env,
        *REVIEWED,
        step("you", "y1", text="Press Done to merge"),
        step("ship", "m1", lane="merge"),
        at="y1",
        done=("r1", "c1"),
    )
    assert verdict(f)["action"] == "you"


# --- Merge, ask to deploy ----------------------------------------------------------------


def test_merge_goes_by_itself_once_reviewed_and_checked_and_lists_it(env):
    pid = project(to="merge")
    f = merge_route(env)
    assert verdict(f)["action"] == "run"
    alone = P.project_view(pid)["limit"]["alone"]
    assert len(alone) == 1 and alone[0]["text"].startswith(
        "Merging csv-worker without asking"
    )
    assert alone[0]["undo"] is True


def test_merge_still_asks_when_no_second_agent_reviewed(env):
    project(to="merge")
    f = merge_route(env, done=("c1",))
    a = verdict(f)
    assert a["action"] == "wait"
    assert "this route has not had a second agent's review" in a["note"]


def test_merge_skips_the_routes_approve_question_once_reviewed(env):
    pid = project(to="merge")
    f = route(
        env,
        *REVIEWED,
        step("you", "y1", text="Press Done to merge"),
        step("ship", "m1", lane="merge"),
        at="y1",
        done=("r1", "c1"),
    )
    a = verdict(f)
    assert a["action"] == "advance"
    assert P.project_view(pid)["limit"]["alone"][0]["text"].startswith("Merging")


def test_merge_stops_before_the_deploy_and_the_production_check(env):
    project(to="merge")
    a = verdict(live_route(env))
    assert a["action"] == "wait"
    assert "asks you before the deploy and the production check" in a["note"]


# --- All the way --------------------------------------------------------------------------


def test_all_the_way_is_refused_without_a_production_check(env):
    pid = project()
    clean_merges(env, 5)
    with pytest.raises(P.ProjectError) as err:
        P.set_limit(pid, {"to": "all", "rollback": "./deploy rollback"})
    assert err.value.code == "no_production_check"
    assert err.value.extra["missing"] == ["a production check"]
    assert P.project_view(pid)["limit"]["to"] == ""


def test_all_the_way_is_refused_without_a_way_back(env):
    pid = project()
    clean_merges(env, 5)
    with pytest.raises(P.ProjectError) as err:
        P.set_limit(pid, {"to": "all", "check": "./check-prod"})
    assert err.value.code == "locked"
    assert err.value.extra["missing"] == ["a way back (a rollback)"]
    # What was typed is kept for when it unlocks.
    assert P.project_view(pid)["limit"]["check"] == "./check-prod"
    assert P.project_view(pid)["limit"]["to"] == ""


def test_all_the_way_is_locked_until_the_track_record_holds(env):
    pid = project()
    clean_merges(env, 3)
    fresh = {o["to"]: o for o in P.project_view(pid)["limit"]["options"]}["all"]
    assert fresh["why"] == (
        "Needs a production check, a way back (a rollback) and 2 more clean merges (3 of 5)."
    )
    body = {"to": "all", "check": "./check-prod", "rollback": "./deploy rollback"}
    with pytest.raises(P.ProjectError) as err:
        P.set_limit(pid, body)
    assert err.value.extra["missing"] == ["2 more clean merges (3 of 5)"]
    opts = {o["to"]: o for o in P.project_view(pid)["limit"]["options"]}
    assert opts["all"]["locked"] is True
    # The commands were kept: only the track record is missing now.
    assert opts["all"]["why"] == "Needs 2 more clean merges (3 of 5)."
    # The number is the project's setting.
    P.set_limit(pid, dict(body, track=3))
    assert P.project_view(pid)["limit"]["to"] == "all"


def test_a_send_back_or_a_failed_check_starts_the_record_again(env):
    pid = project()
    clean_merges(env, 6)
    env.items["m4"]["answer"] = {"op": "send_back", "at": NOW}
    lim = P.project_view(pid)["limit"]
    assert lim["track"] == {"clean": 1, "need": 5}


def all_the_way(env):
    pid = project()
    clean_merges(env, 5)
    P.set_limit(
        pid, {"to": "all", "check": "./check-prod", "rollback": "./deploy rollback"}
    )
    return pid


def finish_runs():
    for t in list(L._RUNNING.values()):
        t.join(5)


def test_all_the_way_goes_through_the_live_stop_and_runs_the_production_check(env):
    pid = all_the_way(env)
    assert P.project_view(pid)["limit"]["says"].startswith("Once a second agent")
    f = live_route(env)
    assert verdict(f)["action"] == "run"  # no stop before the deploy
    f["step_states"]["v1"]["state"] = "running"
    done = {"live": {"stage": "done", "line": "Checked live", "kind": "runs"}}
    a = verdict(f, done)
    assert a == {"action": "wait", "note": "running the production check: ./check-prod"}
    finish_runs()
    a = verdict(f, done)
    assert a["action"] == "done"
    assert a["note"].endswith("the production check passed")
    assert env.ran == ["./check-prod"]


def test_a_failed_production_check_runs_the_rollback_then_tells_the_person(env):
    pid = all_the_way(env)
    env.outcome["check"] = False
    f = live_route(env)
    verdict(f)
    f["step_states"]["v1"]["state"] = "running"
    done = {"live": {"stage": "done", "line": "Checked live", "kind": "runs"}}
    verdict(f, done)
    finish_runs()
    a = verdict(f, done)
    assert a["note"].startswith(
        "the production check failed: said no — running the rollback"
    )
    finish_runs()
    a = verdict(f, done)
    assert env.ran == ["./check-prod", "./deploy rollback"]
    # The route halts with one sentence: that halt is the person's card.
    assert a["action"] == "fail" and a["then"] == "halt"
    assert a["reason"] == (
        "The production check failed: said no. "
        "MindFlock ran the rollback (./deploy rollback) and it worked."
    )
    lim = P.project_view(pid)["limit"]
    assert lim["alone"][0]["text"] == a["reason"]
    # A rollback breaks the track record: All the way locks again.
    assert lim["effective"] == "merge"
    assert lim["track"]["clean"] < 5


def test_a_failed_live_check_runs_the_rollback_too_and_says_if_it_failed(env):
    all_the_way(env)
    env.outcome["rollback"] = False
    f = live_route(env)
    verdict(f)
    f["step_states"]["v1"]["state"] = "running"
    failed = {
        "live": {"stage": "failed", "line": "The page shows an error", "kind": "runs"}
    }
    assert "running the rollback" in verdict(f, failed)["note"]
    finish_runs()
    a = verdict(f, failed)
    assert env.ran == ["./deploy rollback"]
    assert a["action"] == "fail"
    assert "it failed too: said no — production needs you now" in a["reason"]


def test_all_the_way_that_lost_its_lock_stops_at_the_merge_and_says_why(env):
    pid = all_the_way(env)
    env.items["m4"]["check"] = {"state": "failed", "at": NOW}
    a = verdict(live_route(env))
    assert a["action"] == "wait"
    assert "stopped at the merge: All the way still needs" in a["note"]
    assert P.project_view(pid)["limit"]["says"].startswith("All the way is locked")


# --- Undo ---------------------------------------------------------------------------------


def test_undo_stops_a_merge_that_has_not_landed(env, monkeypatch):
    pid = project(to="merge")
    f = merge_route(env)
    verdict(f)
    key = "%s:m1" % f["id"]
    f["step_states"]["m1"]["state"] = "running"
    armed: list = []
    from backend.web.core import lanes

    monkeypatch.setattr(
        lanes, "arm_session", lambda title, lane, **kw: armed.append((title, lane))
    )
    P.undo_route(pid, key)
    assert armed == [(TITLE, "leave")]
    assert P.project_view(pid)["limit"]["alone"][0]["text"].endswith("you took it back")
    # From now on this route asks before its merge.
    f["step_states"]["m1"]["state"] = "pending"
    assert verdict(f)["action"] == "wait"


def test_a_landed_merge_cannot_be_undone_here(env):
    pid = project(to="merge")
    f = merge_route(env)
    verdict(f)
    f["step_states"]["m1"]["state"] = "done"
    f["step_states"]["m1"]["note"] = "https://example.test/pull/12"
    alone = P.project_view(pid)["limit"]["alone"][0]
    assert alone["text"] == "Merged csv-worker without asking"
    assert alone["link"] == "https://example.test/pull/12" and alone["undo"] is False
    with pytest.raises(P.ProjectError) as err:
        P.undo_route(pid, "%s:m1" % f["id"])
    assert err.value.code == "cant_undo"


# --- the store and the routes --------------------------------------------------------------


def test_the_limit_syncs_as_its_own_field_and_missing_means_unset(env):
    pid = project(to="merge")
    assert P.sync_list()["%s~limit" % pid]["to"] == "merge"
    P.sync_delete("%s~limit" % pid)
    assert P.projects()[pid]["limit"]["to"] == ""
    assert L.norm_limit({"to": "everything"})["to"] == ""


def test_only_a_person_sets_the_limit(env):
    pid = project()
    c = TestClient(server.app)
    r = c.post(
        "/api/project/%s/limit" % pid,
        json={"to": "merge"},
        headers={"X-MindFlock-Agent": "session"},
    )
    assert r.status_code == 403 and r.json()["code"] == "person_only"
    r = c.post("/api/project/%s/limit" % pid, json={"to": "merge"})
    assert r.status_code == 200 and r.json()["limit"]["to"] == "merge"
    r = c.post(
        "/api/project/%s/limit" % pid, json={"to": "all", "check": "./check-prod"}
    )
    assert r.status_code == 400 and r.json()["code"] == "locked"
    assert "missing" in r.json()


# --- All the way needs what the live check needs, and never goes on unchecked ------


def test_all_the_way_stays_locked_while_there_is_nowhere_to_check_live(env):
    """The production-check lock asks for exactly what the live stop needs to
    run: Verify knowing where the project's repository runs."""
    pid = project()
    clean_merges(env, 5)
    env.place["kind"] = ""
    body = {"to": "all", "check": "./check-prod", "rollback": "./deploy rollback"}
    with pytest.raises(P.ProjectError) as err:
        P.set_limit(pid, body)
    assert err.value.code == "no_production_check"
    assert err.value.extra["missing"] == [
        "a place to check it live (where acme-app runs)"
    ]
    opts = {o["to"]: o for o in P.project_view(pid)["limit"]["options"]}
    assert opts["all"]["why"] == "Needs a place to check it live (where acme-app runs)."
    env.place["kind"] = "nothing"  # "Nothing to deploy": still nowhere to check
    with pytest.raises(P.ProjectError):
        P.set_limit(pid, body)
    env.place["kind"] = "runs"
    P.set_limit(pid, body)
    assert P.project_view(pid)["limit"]["to"] == "all"
    # Verify forgets where it runs: All the way goes on as "merge" and says why.
    env.place["kind"] = "later"
    lim = P.project_view(pid)["limit"]
    assert lim["effective"] == "merge"
    assert "a place to check it live" in lim["says"]


def test_a_project_with_no_repository_has_nowhere_to_check(env):
    pid = project()
    env.rows[0].pop("git_repo")
    lim = P.project_view(pid)["limit"]
    assert "a place to check it live" in lim["options"][-1]["why"]


def test_all_the_way_holds_instead_of_letting_the_live_stop_skip(env):
    """At run time the live stop would skip (nowhere set up): All the way
    holds and asks, it never goes on to the production check unchecked."""
    pid = all_the_way(env)
    env.live.update(id="w1", stage="done", kind="")
    f = live_route(env)
    a = verdict(f)
    assert a["action"] == "wait"
    assert "there is nowhere to check it live" in a["note"]
    assert env.ran == []
    held = P.project_view(pid)["limit"]["held"]
    assert [h["title"] for h in held] == [TITLE]
    # Go ahead is the person's answer: the stop then runs as the route says.
    P.go_ahead(pid, held[0]["key"])
    assert verdict(f)["action"] == "run"


def test_all_the_way_waits_for_the_merge_to_be_seen_then_asks(env):
    pid = all_the_way(env)
    env.live.update(id="", stage="", kind="")
    f = live_route(env)
    a = verdict(f)
    assert a == {
        "action": "wait",
        "note": "waiting for the merge to be seen before checking it live",
    }
    assert P.project_view(pid)["limit"]["held"] == []
    key = "%s:v1" % f["id"]
    P.route_note(key, dict(P.route_entry(key), at=NOW - L.SEEN_WAIT_S - 1))
    assert "nowhere to check it live" in verdict(f)["note"]
    assert P.project_view(pid)["limit"]["held"][0]["title"] == TITLE


def test_a_live_stop_that_skipped_itself_is_not_a_check(env):
    """The live stop let itself through mid-way ("nowhere to check live"):
    All the way treats it as not checked, holds, and runs nothing."""
    from backend.web.core.flight_kinds import live as LV

    pid = all_the_way(env)
    f = live_route(env)
    assert verdict(f)["action"] == "run"
    f["step_states"]["v1"]["state"] = "running"
    skipped = {"live": {"stage": "done", "line": "", "kind": "later"}}
    planned = F.next_action(f, dict({"session": {"present": True}}, **skipped), NOW)
    assert planned == {"action": "advance", "note": LV.NOWHERE_NOTE}
    a = verdict(f, skipped)
    assert a["action"] == "wait"
    assert "the live check was skipped" in a["note"]
    assert env.ran == []
    # It stays held on the next look too, until the person says go.
    assert verdict(f, skipped)["action"] == "wait"
    held = P.project_view(pid)["limit"]["held"]
    P.go_ahead(pid, held[0]["key"])
    assert verdict(f, skipped)["action"] == "advance"
