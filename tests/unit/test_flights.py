"""Flights: the stores, the step registry, the built-ins, the normaliser and
the pure planner (``backend.web.core.flights``). No I/O beyond a tmp store."""

import copy
import json

import pytest

from backend.web.core import flights as F

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    yield tmp_path / "flights"


def plan_of(*steps, name="P"):
    return F.save_plan({"name": name, "steps": list(steps)}, now=NOW)


def step(kind, sid=None, on_fail="halt", **config):
    out = {"kind": kind, "config": config, "on_fail": on_fail}
    if sid:
        out["id"] = sid
    return out


def sess(**kw):
    base = {"present": True, "status": "running", "activity": "idle"}
    base.update(kw)
    return base


def fly(*steps, session="s", subject=None, **kw):
    p = plan_of(*steps)
    return F.take_off(p, session=session, subject=subject, now=NOW, **kw)


def ap(f, lane, **kw):
    """An autopilot record THIS flight armed for ``lane``."""
    rec = {"source": "flight", "item": f["id"], "lane": lane, "depth": lane}
    rec.update(kw)
    return rec


def run_step(f, now=NOW):
    """Apply a ``run`` for the current pending step (what the driver does)."""
    a = F.next_action(f, {"session": sess()}, now)
    assert a["action"] == "run", a
    return F.apply(f, a, now)


# --------------------------------------------------------------------------- #
# Registry + normaliser
# --------------------------------------------------------------------------- #
def test_kinds_registry_drives_the_editor():
    dto = F.kinds_dto()
    kinds = [k["kind"] for k in dto["kinds"]]
    # The built-ins come first, in registry order; the plug-in kinds
    # (core/flight_kinds/, docs/flights.md "Round 15") follow them.
    assert kinds[:12] == [
        "agent",
        "split",
        "join",
        "ship",
        "verify",
        "you",
        "wait",
        "reviews",
        "checks",
        "command",
        "ticket",
        "notify",
    ]
    for k in dto["kinds"]:
        assert k["actor"] in ("robot", "you")
        assert k["default_title"] and k["label"] and k["summary"]
        for fld in k["fields"]:
            assert fld["type"] in (
                "text",
                "textarea",
                "int",
                "bool",
                "select",
                "duration",
            )
            if fld["type"] == "select":
                # A dynamic select (the Loop's back_to) is filled by the editor.
                assert fld["options"] or fld.get("dynamic") in (
                    "stops_before",
                    "chains",
                    "sessions",
                )
    assert dto["on_fail"] == ["halt", "agent", "skip", "you"]


@pytest.mark.parametrize(
    "raw,field",
    [
        ({"kind": "teleport"}, "steps[0].kind"),
        ({"kind": "ship", "config": {"lane": "deploy"}}, "steps[0].config.lane"),
        ({"kind": "command", "config": {}}, "steps[0].config.command"),
        ({"kind": "wait", "config": {"until": "25:99"}}, "steps[0].config.until"),
        ({"kind": "verify", "config": {"who": "robot"}}, "steps[0].config.who"),
        ({"kind": "agent", "on_fail": "panic"}, "steps[0].on_fail"),
        ("nope", "steps[0]"),
    ],
)
def test_strict_normaliser_names_the_bad_field(raw, field):
    with pytest.raises(F.PlanError) as err:
        F.normalize_plan({"name": "x", "steps": [raw]})
    assert err.value.field == field


def test_plan_needs_steps_name_and_at_most_forty():
    with pytest.raises(F.PlanError) as e1:
        F.normalize_plan({"name": "x", "steps": []})
    assert e1.value.field == "steps"
    with pytest.raises(F.PlanError) as e2:
        F.normalize_plan({"steps": [step("agent")]})
    assert e2.value.field == "name"
    with pytest.raises(F.PlanError):
        F.normalize_plan({"name": "x", "steps": [step("agent")] * 41})
    with pytest.raises(F.PlanError) as e3:
        F.normalize_plan(
            {"name": "x", "trigger": {"kind": "cron"}, "steps": [step("agent")]}
        )
    assert e3.value.field == "trigger.kind"


def test_a_push_stops_name_follows_where_it_carries_the_work_until_renamed():
    # Judge 7 newcomer 8: set to Open PR, a stop still named Push read wrong.
    p = F.normalize_plan(
        {
            "name": "x",
            "steps": [
                dict(step("ship", lane="pr"), title="Push"),
                dict(step("ship", lane="commit"), title="Merge when green"),
                dict(step("ship", lane="merge"), title="Ship it to main"),
                dict(step("ship", lane="push"), title="Open PR"),
            ],
        }
    )
    assert [s["title"] for s in p["steps"]] == [
        "Open PR",
        "Commit",
        "Ship it to main",  # a name the person gave stays
        "Push",
    ]


def test_steps_get_ids_titles_and_defaults():
    p = F.normalize_plan(
        {
            "name": "x",
            "steps": [
                step("ship", sid="a", lane="merge"),
                step("ship", sid="a"),  # duplicate id: renumbered
                step("wait", minutes=5),
                step("wait", until="18:30"),
                step("you", items="one\n\ntwo", on_fail="agent"),
                step("reviews"),
            ],
        }
    )
    ids = [s["id"] for s in p["steps"]]
    assert len(set(ids)) == 6 and ids[0] == "a"
    assert [s["title"] for s in p["steps"][:4]] == [
        "Merge when green",
        "Push",
        "Wait 5 min",
        "Wait until 18:30",
    ]
    assert p["steps"][1]["config"]["lane"] == "push"
    assert p["steps"][3]["config"] == {"seconds": 0, "minutes": 0, "until": "18:30"}
    assert p["steps"][4]["config"]["items"] == ["one", "two"]
    assert p["steps"][4]["on_fail"] == "halt"  # a you step cannot fail
    assert p["steps"][5]["config"] == {
        "quiet_minutes": 10,
        "max_rounds": 5,
        "include_bots": True,
        "require_reviewer": "",
        "reviewer_wait_minutes": 10,
        "reply_declined": False,
        "each_round": "",
    }


def test_lenient_normaliser_drops_junk_steps():
    steps = F.normalize_steps(
        [step("teleport"), "x", step("notify", text="hi")], strict=False
    )
    assert [s["kind"] for s in steps] == ["notify"]


# --------------------------------------------------------------------------- #
# Plans store + built-ins
# --------------------------------------------------------------------------- #
def test_builtins_are_seeded_first_and_shaped_as_documented():
    plans = F.list_plans()
    assert [p["id"] for p in plans[: len(F.BUILTIN_IDS)]] == list(F.BUILTIN_IDS)
    t = F.get_plan("builtin:ticket")
    assert (
        t["name"] == "Ticket to merge"
        and t["builtin"]
        and t["trigger"]["kind"] == "ticket"
    )
    assert [s["kind"] for s in t["steps"]] == [
        "agent",
        "ship",
        "ship",
        "verify",
        "ship",
        "reviews",
        "checks",
        "you",
        "ship",
        "ticket",
        # Merged is not done (wave 1.28): checked live where it runs.
        "live",
    ]
    assert [s["config"].get("lane") for s in t["steps"] if s["kind"] == "ship"] == [
        "commit",
        "push",
        "pr",
        "merge",
    ]
    assert t["steps"][-2]["config"]["comment"] == "Merged by MindFlock"
    v = F.get_plan("builtin:verify")
    assert v["steps"][0]["config"] == {
        "where": "live",
        "ready": "on_branch",
        "ready_minutes": 0,
        "who": "both",
        "ask": "here",
        "notes": "",
        "post_to_pr": False,
    }


def test_save_edit_delete_and_reset(tmp_path):
    p = plan_of(step("notify", text="x"), name="Mine")
    assert p["id"].startswith("p_") and not p["builtin"] and p["updated"] == NOW
    p2 = F.save_plan(dict(p, name="Renamed"))
    assert p2["id"] == p["id"] and F.get_plan(p["id"])["name"] == "Renamed"
    assert [x["name"] for x in F.list_plans()][len(F.BUILTIN_IDS) :] == ["Renamed"]
    with pytest.raises(F.FlightError) as err:
        F.save_plan(dict(p, id="p_nope"))
    assert err.value.status == 404
    # Built-ins are editable, and deleting one resets it.
    t = F.get_plan("builtin:ticket")
    F.save_plan(dict(t, name="My ticket flow", steps=t["steps"][:2]))
    assert F.get_plan("builtin:ticket")["name"] == "My ticket flow"
    assert F.delete_plan("builtin:ticket") == "reset"
    assert F.get_plan("builtin:ticket")["name"] == "Ticket to merge"
    F.save_plan(dict(t, name="Again"))
    assert F.reset_plan("builtin:ticket")["name"] == "Ticket to merge"
    assert F.reset_plan(p["id"]) is None
    assert F.delete_plan(p["id"]) == "deleted"
    assert F.get_plan(p["id"]) is None
    assert F.delete_plan(p["id"]) == ""


def test_strict_read_for_sync_raises_on_a_corrupt_file(_store):
    plan_of(step("notify"), name="A")
    assert set(F.read_plans_strict()) >= set(F.BUILTIN_IDS)
    (_store / "plans.json").write_text("{nope")
    with pytest.raises(ValueError):
        F.read_plans_strict()


def test_put_plan_is_the_sync_write():
    F.put_plan(
        "p_remote",
        {"name": "From mac", "steps": [step("wait", minutes=3)], "updated": 5.0},
    )
    got = F.get_plan("p_remote")
    assert got["name"] == "From mac" and got["updated"] == 5.0
    with pytest.raises(ValueError):
        F.put_plan("p_bad", {"name": "x", "steps": [step("teleport")]})


@pytest.mark.parametrize(
    "kind,depth,want",
    [
        ("ticket", "commit", "builtin:ticket@commit"),
        ("ticket", "push", "builtin:ticket@push"),
        ("ticket", "pr", "builtin:ticket@pr"),
        ("ticket", "merge", "builtin:ticket@merge"),
        ("issue", "pr", "builtin:ticket@pr"),
        ("pr", "push", "builtin:pr@push"),
        ("pr", "pr", "builtin:pr@pr"),
        ("schedule", "pr", "builtin:schedule@pr"),
        ("ticket", "off", ""),
        ("ticket", "agent", ""),
        ("nope", "pr", ""),
    ],
)
def test_plan_for_depth(kind, depth, want):
    assert F.plan_for_depth(kind, depth) == want


def test_a_depth_is_the_ship_ladder_only():
    """A per-source depth behaves exactly as the fast-track it replaced: the
    agent, then commit → push → pr → merge cut at the depth — no verify,
    reviews, checks, you or ticket step, and nothing asks first."""
    cut = F.get_plan("builtin:ticket@pr")
    assert [(s["kind"], s["title"]) for s in cut["steps"]] == [
        ("agent", "Agent works the ticket"),
        ("ship", "Commit"),
        ("ship", "Push"),
        ("ship", "Open PR"),
    ]
    assert [s["id"] for s in cut["steps"]] == ["s1", "s2", "s3", "s4"]
    assert cut["id"] == "builtin:ticket@pr" and cut["name"] == "Open a PR"
    merge = F.get_plan("builtin:ticket@merge")
    assert [s["config"].get("lane") for s in merge["steps"][1:]] == [
        "commit",
        "push",
        "pr",
        "merge",
    ]
    assert all(s["config"]["ask_first"] is False for s in merge["steps"][1:])
    assert {s["kind"] for s in merge["steps"]} == {"agent", "ship"}
    assert [s["kind"] for s in F.get_plan("builtin:schedule@commit")["steps"]] == [
        "agent",
        "ship",
    ]
    assert [s["title"] for s in F.get_plan("builtin:pr@push")["steps"]] == [
        "Agent addresses the review comments",
        "Commit",
        "Push",
    ]
    # The agent step follows the built-in as edited; the built-in itself is
    # unchanged by any of this.
    t = F.get_plan("builtin:ticket")
    t["steps"][0]["title"] = "My agent"
    F.save_plan(t)
    assert F.get_plan("builtin:ticket@commit")["steps"][0]["title"] == "My agent"
    assert len(F.get_plan("builtin:ticket")["steps"]) == 11
    assert F.get_plan("builtin:nope@pr") is None
    with pytest.raises(F.PlanError):
        F.save_plan(dict(cut))


# --------------------------------------------------------------------------- #
# Take-off
# --------------------------------------------------------------------------- #
def test_attach_starts_at_the_first_non_agent_step():
    f = fly(step("agent"), step("ship", lane="commit"), step("notify"), attach=True)
    assert f["cursor"] == 1 and f["state"] == "running"
    assert f["step_states"]["s1"]["state"] == "skipped"
    # One line per stop passed over, saying why (flow-polish round).
    assert f["history"][-1]["event"] == "skipped"
    assert "no prompt to send" in f["history"][-1]["note"]


def test_attach_to_a_busy_session_runs_its_agent_step_on_that_work():
    """Attached while the agent is still on its task: that unfinished work is
    the agent step, still running — skipping it started a review of an
    empty branch."""
    f = fly(step("agent", prompt="go"), step("review"), attach=True, busy="queued")
    assert f["cursor"] == 0
    ss = f["step_states"]["s1"]
    assert ss["state"] == "running" and ss["detail"] == {"seeded": True}
    assert f["history"][-1]["note"] == "the session's work in progress"
    a = F.next_action(f, {"session": sess(activity="working")}, NOW + 1)
    assert a["action"] == "wait"  # never "run": nothing is typed on top
    # start_at wins; a route that doesn't open with an agent step is as before.
    f2 = fly(
        step("agent"),
        step("review"),
        session="t2",
        attach=True,
        busy="working",
        start_at="s2",
    )
    assert f2["cursor"] == 1
    f3 = fly(step("notify"), step("agent"), session="t3", attach=True, busy="working")
    assert f3["cursor"] == 0 and f3["step_states"]["s1"]["state"] == "pending"


def test_start_at_and_unknown_step():
    f = fly(step("agent"), step("notify"), step("wait"), start_at="s3")
    assert f["cursor"] == 2
    with pytest.raises(F.FlightError) as err:
        fly(step("agent"), session="t", start_at="zz")
    assert err.value.error == "unknown_step"


def test_seeded_first_agent_step_is_already_running():
    f = fly(step("agent", prompt="go"), step("notify"), seeded=True)
    assert f["cursor"] == 0
    ss = f["step_states"]["s1"]
    assert ss["state"] == "running" and ss["detail"] == {"seeded": True}
    a = F.next_action(f, {"session": sess(activity="working")}, NOW + 1)
    assert a["action"] == "wait"  # never "run" — the prompt is already sent


def test_one_flight_per_session_and_halted_ones_are_replaced():
    f1 = fly(step("notify"), session="t")
    with pytest.raises(F.FlightError) as err:
        fly(step("notify"), session="t")
    assert err.value.status == 409 and err.value.error == "in_flight"
    F.mutate(
        f1["id"],
        lambda f: F.apply(f, {"action": "fail", "reason": "x", "then": "halt"}, NOW),
    )
    assert F.get(f1["id"])["state"] == "halted"
    f2 = fly(step("notify"), session="t")
    assert F.get(f1["id"])["state"] == "cancelled"
    assert F.for_session("t")["id"] == f2["id"]


def test_arm_pending_before_the_session_exists():
    f = F.arm_pending(
        "sc-12-fix",
        "builtin:ticket",
        {"kind": "ticket", "source": "sc", "id": "12", "title": "Fix"},
    )
    assert (
        f["session"] == "sc-12-fix" and f["state"] == "running" and f["by"] == "intake"
    )
    assert f["step_states"]["s1"]["state"] == "running"
    assert f["subject"]["kind"] == "ticket" and f["subject"]["id"] == "12"
    with pytest.raises(F.FlightError):
        F.arm_pending("x", "nope", {})


def test_fill_prompt_placeholders():
    f = {
        "subject": {"kind": "ticket", "id": "sc-9", "title": "Fix login"},
        "branch": "b1",
        "plan_name": "P",
    }
    assert (
        F.fill_prompt("{ticket}|{pr}|{branch}|{subject}|{other}", f)
        == "sc-9||b1|Fix login|{other}"
    )
    pr = {
        "subject": {"kind": "pr", "id": "7", "url": "https://x/7"},
        "branch": "",
        "plan_name": "P",
    }
    assert F.fill_prompt("{pr} {subject}", pr) == "https://x/7 7"


# --------------------------------------------------------------------------- #
# The planner: kinds
# --------------------------------------------------------------------------- #
def test_session_holds_are_visible_waits():
    f = fly(step("ship", lane="push"))
    for s, note in [
        ({"present": False}, "waiting for s to start"),
        ({"present": False, "pending": True}, "the session is starting"),
        (sess(status="paused"), "the session is paused — resume it to carry on"),
    ]:
        a = F.next_action(f, {"session": s}, NOW)
        assert a == {"action": "wait", "note": note}
    # A sleeping session is not a hold (the driver wakes it).
    assert F.next_action(f, {"session": sess(sleeping=True)}, NOW)["action"] == "run"
    # A step that needs no session runs without one.
    g = fly(step("wait", minutes=1), session="")
    assert F.next_action(g, {"session": {"present": False}}, NOW)["action"] == "run"


def test_agent_step_settles_like_autopilot():
    f = run_step(fly(step("agent", prompt="do it")))
    t = NOW
    a = F.next_action(f, {"session": sess(activity="working")}, t + 1)
    assert a["action"] == "wait" and a["detail"]["worked_at"] == t + 1
    f = F.apply(f, a, t + 1)
    a = F.next_action(f, {"session": sess()}, t + 2)
    assert a["note"] == "the agent just went idle"
    f = F.apply(f, a, t + 2)
    for s, note in [
        (sess(queue_pending=True), "the prompt queue still has work"),
        (
            sess(background_waiting=True),
            "a background job the agent started is still waiting",
        ),
        (sess(limited=True), "usage limit — waiting for the window to reopen"),
    ]:
        assert F.next_action(f, {"session": s}, t + 40)["note"] == note
    assert (
        F.next_action(f, {"session": sess()}, t + 10)["note"]
        == "confirming the agent is done"
    )
    assert F.next_action(f, {"session": sess()}, t + 33)["action"] == "done"


def test_agent_step_needs_work_evidence_then_gives_up():
    f = run_step(fly(step("agent", prompt="x")))
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW + 1), NOW + 1)
    a = F.next_action(f, {"session": sess()}, NOW + 40)
    assert a["note"] == "waiting for the agent to start"
    # A turn that ended after the step began is evidence too.
    a = F.next_action(f, {"session": sess(turn_ended_at=NOW + 20)}, NOW + 40)
    assert a["action"] == "done"
    a = F.next_action(f, {"session": sess()}, NOW + F.AGENT_START_DEADLINE_S + 5)
    assert a["action"] == "fail" and a["then"] == "halt"


def test_agent_step_with_no_prompt_only_waits_for_settle():
    f = fly(step("agent"))
    f = F.apply(f, {"action": "run", "detail": {"no_prompt": True}}, NOW)
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW + 1), NOW + 1)
    assert F.next_action(f, {"session": sess()}, NOW + 40)["action"] == "done"


def test_ship_step_follows_the_autopilot_record():
    f = run_step(fly(step("ship", lane="push")))
    assert (
        F.next_action(f, {"session": sess(), "autopilot": None}, NOW)["action"]
        == "fail"
    )
    running = ap(f, "push", state="running", step="push", note="pushing")
    assert (
        F.next_action(f, {"session": sess(), "autopilot": running}, NOW)["note"]
        == "pushing"
    )
    held = ap(f, "push", state="done", depth="commit", ask_first=True)
    assert (
        "your go"
        in F.next_action(f, {"session": sess(), "autopilot": held}, NOW)["note"]
    )
    halted = ap(f, "push", state="halted", reason="hooks failed")
    a = F.next_action(f, {"session": sess(), "autopilot": halted}, NOW)
    assert a["action"] == "fail" and a["reason"] == "hooks failed"
    done = ap(f, "push", state="done", url="")
    a = F.next_action(f, {"session": sess(), "autopilot": done}, NOW)
    assert a["action"] == "done"
    f = F.apply(f, a, NOW)
    assert f["state"] == "done" and f["finished"] == NOW


def _vfacts(**kw):
    """A Verify stop's facts (``flight_driver._verify_obs``). ``outcome`` is
    the newest check's (test_plans.OUTCOMES), ``latest_run_at`` when it
    started — only a check from this attempt counts."""
    base = {
        "plan": "s",
        "branch": "b",
        "state": "generated",
        "steps": ["s1"],
        "failed": [],
        "live": False,
        "live_branch": "main",
        "latest_run_at": 0.0,
        "outcome": "",
        "confirm_items": [],
    }
    base.update(kw)
    return base


def _vcheck(outcome, at=NOW, **kw):
    """A self-verify of this attempt that settled ``outcome``."""
    return _vfacts(outcome=outcome, latest_run_at=at, **kw)


def test_verify_step_starts_the_check_parks_and_settles():
    """Self-verify: the stop sets up the session's plan (nothing is
    written), starts the agent's own check, parks on you while it needs you,
    and carries on once you confirm."""
    f = run_step(fly(step("verify", who="both")))
    assert (
        F.next_action(f, {"session": sess(), "verify": {}}, NOW)["note"]
        == "getting the check ready"
    )
    assert (
        F.next_action(f, {"session": sess(), "verify": {}}, NOW + 4000)["action"]
        == "fail"
    )
    a = F.next_action(f, {"session": sess(), "verify": _vfacts()}, NOW)
    assert a["action"] == "run" and a["phase"] == "agent_run"
    f = F.apply(
        f, dict(a, detail=dict(a["detail"], run_started=True, run_started_at=NOW)), NOW
    )
    assert f["step_states"]["s1"]["state"] == "running"
    running = _vfacts(state="running", outcome="verifying", latest_run_at=NOW)
    a = F.next_action(f, {"session": sess(), "verify": running}, NOW)
    assert a["note"] == "the agent is verifying its work"
    need = _vcheck("needs_you", confirm_items=["look at it"])
    a = F.next_action(f, {"session": sess(), "verify": need}, NOW)
    assert a["action"] == "you" and a["detail"]["items"] == ["look at it"]
    assert a["detail"]["ask"] == "confirm"
    f = F.apply(f, a, NOW)
    assert (
        f["state"] == "waiting_you" and f["step_states"]["s1"]["state"] == "waiting_you"
    )
    # Still waiting on a person: no second "you" (it would re-announce).
    assert F.next_action(f, {"session": sess(), "verify": need}, NOW)["action"] == (
        "wait"
    )
    # Confirmed (POST /api/test-plans/{id}/confirm): the flight carries on.
    a = F.next_action(f, {"session": sess(), "verify": _vcheck("passed")}, NOW)
    assert a["action"] == "done"
    assert F.apply(f, a, NOW)["state"] == "done"


def test_verify_legacy_wait_live_agent_only_and_failures():
    """A plan written before where/ready (``wait_live=True``) still waits for
    the live mark, then judges the check (where=live, ready=on_branch)."""
    f = run_step(fly(step("verify", who="agent", wait_live=True)))
    v = _vfacts()
    assert (
        "reach main" in F.next_action(f, {"session": sess(), "verify": v}, NOW)["note"]
    )
    a = F.next_action(f, {"session": sess(), "verify": _vfacts(live=True)}, NOW)
    assert a["action"] == "run" and a["phase"] == "agent_run"
    v = _vcheck("passed", live=True)
    assert F.next_action(f, {"session": sess(), "verify": v}, NOW)["action"] == "done"
    v = _vcheck("failed", failed=["login works"], live=True)
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW)
    assert a["action"] == "fail" and "login works" in a["reason"]
    v = _vcheck("blocked", live=True, error="the session's window is gone")
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW)
    assert a["action"] == "you" and "window is gone" in a["note"]


def test_verify_live_on_branch_agent_only_and_failures():
    """The same stop in the where/ready vocabulary."""
    f = run_step(fly(step("verify", who="agent", where="live", ready="on_branch")))
    assert f["steps"][0]["config"]["where"] == "live"
    assert "wait_live" not in f["steps"][0]["config"]
    v = _vfacts()
    assert (
        F.next_action(f, {"session": sess(), "verify": v}, NOW)["note"]
        == "waiting for the work to reach main"
    )
    v = _vcheck("passed", live=True)
    assert F.next_action(f, {"session": sess(), "verify": v}, NOW)["action"] == "done"
    v = _vcheck("failed", failed=["login works"], live=True)
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW + 2)
    assert a["action"] == "fail" and "login works" in a["reason"]


def test_verify_kind_reads_as_a_stop_and_halts_by_default():
    spec = F.STEP_KINDS["verify"]
    assert spec["summary"] == (
        "The session's agent verifies its own work and shows its evidence; "
        "anything only you can check waits for you."
    )
    assert spec["default_on_fail"] == "halt"
    kinds = {k["kind"]: k for k in F.kinds_dto()["kinds"]}
    assert kinds["verify"]["default_on_fail"] == "halt"
    assert F.normalize_step({"kind": "verify"})["on_fail"] == "halt"


def test_failed_behaviors_halt_the_route_with_the_count():
    f = run_step(fly(step("verify", who="both"), step("notify")))
    v = _vcheck("failed", at=NOW + 1, failed=["login works", "logout works"])
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW + 2)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert a["reason"] == "Failed · 2: login works; logout works"
    f = F.apply(f, a, NOW + 2)
    assert f["state"] == "halted" and f["step_states"]["s1"]["state"] == "failed"
    assert f["reason"].startswith("Failed · 2")


def test_let_the_agent_fix_it_then_the_behaviors_are_checked_again():
    """Halted → op_fix (the agent's turn) → the stop runs again → the old
    check is from before this attempt: a new self-verify starts → a pass
    carries the route on; a fresh failure halts it again."""
    f = run_step(fly(step("verify", who="both"), step("notify")))
    old = _vcheck("failed", failed=["login works"])
    f = F.apply(
        f, F.next_action(f, {"session": sess(), "verify": old}, NOW + 1), NOW + 1
    )
    assert f["state"] == "halted"
    f = F.op_fix(f, "s1", now=NOW + 10)
    ss = f["step_states"]["s1"]
    assert (
        f["state"] == "running" and ss["detail"]["phase"] == "fix" and ss["rounds"] == 1
    )
    with pytest.raises(F.FlightError):
        F.op_fix(copy.deepcopy(f), "s1", now=NOW + 11)
    # The agent worked and went idle: the stop runs again.
    worked = sess(activity="idle", turn_ended_at=NOW + 50)
    a = F.next_action(f, {"session": worked}, NOW + 60)
    f = F.apply(f, a, NOW + 60)
    a = F.next_action(f, {"session": worked}, NOW + 60 + F.IDLE_SETTLE_S + 1)
    assert a["action"] == "run" and a.get("retry"), a
    f = F.apply(f, a, NOW + 100)
    assert f["step_states"]["s1"]["since"] == NOW + 100
    # The failed check on record is from before this attempt: check again.
    a = F.next_action(f, {"session": sess(), "verify": old}, NOW + 101)
    assert a["action"] == "run" and a["phase"] == "agent_run"
    f = F.apply(
        f,
        dict(a, detail=dict(a["detail"], run_started=True, run_started_at=NOW + 101)),
        NOW + 101,
    )
    running = _vfacts(state="running", outcome="verifying", latest_run_at=NOW + 101)
    assert (
        F.next_action(f, {"session": sess(), "verify": running}, NOW + 102)["action"]
        == "wait"
    )
    # Fixed: the new check passed → the route carries on.
    ok = _vcheck("passed", at=NOW + 101)
    a = F.next_action(f, {"session": sess(), "verify": ok}, NOW + 200)
    assert a["action"] == "done"
    # …or the new check failed again → halted again.
    again = _vcheck("failed", at=NOW + 101, failed=["login works"])
    a = F.next_action(f, {"session": sess(), "verify": again}, NOW + 200)
    assert a["action"] == "fail" and a["then"] == "halt"


def test_a_person_who_says_it_doesnt_work_fails_the_stop():
    """A person confirming "not verified" settles the check ``failed``: the
    stop fails with their steps (or their note when none failed)."""
    f = run_step(fly(step("verify", who="both")), now=NOW + 100)
    v = _vcheck("failed", at=NOW + 100, failed=["it looks right"])
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW + 101)
    assert a["action"] == "fail" and a["reason"] == "Failed · 1: it looks right"
    v = _vcheck("failed", at=NOW + 100, outcome_note="the badge is gone")
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW + 101)
    assert a["reason"] == "a person said it doesn't work: the badge is gone"


def test_retry_on_a_halted_verify_checks_again():
    f = run_step(fly(step("verify", who="agent")))
    old = _vfacts(failed=["curl it"], failed_at=NOW)
    f = F.apply(
        f, F.next_action(f, {"session": sess(), "verify": old}, NOW + 1), NOW + 1
    )
    f = F.op_retry(f, "s1", now=NOW + 5)
    f = run_step(f, now=NOW + 6)
    a = F.next_action(f, {"session": sess(), "verify": old}, NOW + 7)
    assert a["action"] == "run" and a["phase"] == "agent_run"


def test_a_route_parked_on_verify_needs_you():
    f = run_step(fly(step("verify", who="you")))
    v = _vcheck("needs_you", confirm_items=["look"])
    f = F.apply(f, F.next_action(f, {"session": sess(), "verify": v}, NOW), NOW)
    assert f["state"] == "waiting_you"


def test_verify_who_you_still_starts_the_agent_then_asks_you():
    """Self-verify: "Only me" still has the agent write and walk its steps
    (there is nothing to check otherwise) — the run asks for the person's
    sign-off (``confirm``), so even an all-pass check waits on them."""
    f = run_step(fly(step("verify", who="you")))
    a = F.next_action(f, {"session": sess(), "verify": _vfacts()}, NOW)
    assert a["action"] == "run" and a["phase"] == "agent_run"
    v = _vcheck("needs_you")  # all passed, waiting on the sign-off
    a = F.next_action(f, {"session": sess(), "verify": v}, NOW)
    assert a["action"] == "you" and a["note"] == "confirm the check"
    assert a["detail"]["items"] == ["Every step passed — confirm it works"]


def test_you_step_parks_and_done_advances():
    f = fly(step("you", text="Approve it", items=["a", "b"]), step("notify"))
    a = F.next_action(f, {"session": {"present": False}}, NOW)
    assert a["action"] == "you" and a["note"] == "Approve it"
    f = F.apply(f, a, NOW)
    assert f["state"] == "waiting_you"
    assert F.you_text(f) == ("Approve it", ["a", "b"])
    with pytest.raises(F.FlightError) as err:
        F.op_done(copy.deepcopy(f), "s2", now=NOW)
    assert err.value.error == "not_waiting"
    f = F.op_done(f, "s1", "lgtm", now=NOW + 5)
    assert f["cursor"] == 1 and f["state"] == "running"
    assert f["step_states"]["s1"]["state"] == "done"


def test_wait_step_minutes_and_until():
    f = fly(step("wait", minutes=5))
    a = F.next_action(f, {}, NOW)
    assert a["action"] == "run"
    f = F.apply(f, dict(a, detail={"until": NOW + 300}), NOW)
    assert F.next_action(f, {}, NOW + 100)["note"] == "3 min left"
    assert F.next_action(f, {}, NOW + 300)["action"] == "done"
    until = F.next_until("00:00", NOW)
    assert NOW < until <= NOW + 86400


def test_reviews_step_rounds():
    f = run_step(fly(step("reviews", quiet_minutes=10, max_rounds=1)))
    f = F.apply(f, {"action": "run", "phase": "x", "detail": {"phase": "watch"}}, NOW)
    o = {"session": sess(pr_url="https://pr/1")}
    assert (
        F.next_action(f, {"session": sess()}, NOW)["note"]
        == "waiting for the pull request"
    )
    assert F.next_action(f, {"session": sess()}, NOW + 2000)["action"] == "fail"
    # The comments already open when the step began are its first round: no
    # earlier stop handed them to the agent.
    a = F.next_action(f, dict(o, reviews={"ids": ["1"]}), NOW + 1)
    assert a["action"] == "wait" and a["detail"] == {"seen": [], "seeded": True}
    f = F.apply(f, a, NOW + 1)
    a = F.next_action(f, dict(o, reviews={"ids": ["1", "2"]}), NOW + 60)
    assert a["action"] == "run" and a["phase"] == "send"
    assert a["comments"] == ["1", "2"]
    f = F.apply(
        f,
        dict(
            a,
            detail={
                "phase": "agent",
                "phase_since": NOW + 60,
                "seen": ["1", "2"],
                "review_rounds": 1,
            },
        ),
        NOW + 60,
    )
    f = F.apply(
        f,
        F.next_action(
            f, dict(o, session=sess(pr_url="u", activity="working")), NOW + 70
        ),
        NOW + 70,
    )
    f = F.apply(
        f, F.next_action(f, dict(o, session=sess(pr_url="u")), NOW + 80), NOW + 80
    )
    a = F.next_action(f, dict(o, session=sess(pr_url="u")), NOW + 120)
    assert a["action"] == "run" and a["phase"] == "push"
    f = F.apply(f, dict(a, detail={"phase": "push"}), NOW + 120)
    a = F.next_action(
        f, dict(o, autopilot=ap(f, "push", state="running", note="pushing")), NOW + 130
    )
    assert a["note"] == "pushing"
    mine = {"state": "done", "source": "session", "lane": "push"}
    assert F.next_action(f, dict(o, autopilot=mine), NOW + 135)["note"] == F._BUSY_NOTE
    a = F.next_action(f, dict(o, autopilot=ap(f, "push", state="done")), NOW + 140)
    assert a["detail"]["phase"] == "watch" and a["detail"]["quiet_since"] == NOW + 140
    f = F.apply(f, a, NOW + 140)
    assert (
        F.next_action(f, dict(o, reviews={"ids": ["1", "2"]}), NOW + 200)["action"]
        == "wait"
    )
    # A third comment past max_rounds fails.
    a = F.next_action(f, dict(o, reviews={"ids": ["1", "2", "3"]}), NOW + 300)
    assert a["action"] == "fail"
    assert a["reason"] == "comments still open after 1 round — it needs a human review"
    # Quiet long enough: done.
    a = F.next_action(f, dict(o, reviews={"ids": ["1", "2"]}), NOW + 140 + 600)
    assert a["action"] == "done"


def test_checks_step():
    f = run_step(fly(step("checks", timeout_minutes=5)))
    assert (
        F.next_action(f, {"session": sess(), "checks": {"verdict": "ok"}}, NOW)[
            "action"
        ]
        == "done"
    )
    assert (
        F.next_action(f, {"session": sess(), "checks": {"verdict": "none"}}, NOW + 10)[
            "action"
        ]
        == "wait"
    )
    assert (
        F.next_action(f, {"session": sess(), "checks": {"verdict": "none"}}, NOW + 200)[
            "action"
        ]
        == "done"
    )
    a = F.next_action(
        f,
        {
            "session": sess(),
            "checks": {"verdict": "failed", "failing": ["lint", "test"]},
        },
        NOW,
    )
    assert a["action"] == "fail" and a["reason"] == "failing checks: lint, test"
    assert (
        F.next_action(f, {"session": sess(), "checks": {"verdict": "pending"}}, NOW)[
            "note"
        ]
        == "checks are running"
    )
    assert (
        F.next_action(
            f, {"session": sess(), "checks": {"verdict": "pending"}}, NOW + 400
        )["action"]
        == "fail"
    )


def test_command_step():
    f = run_step(fly(step("command", command="make test")))
    assert (
        F.next_action(f, {"session": sess(), "command": {"running": True}}, NOW)["note"]
        == "running: make test"
    )
    a = F.next_action(
        f,
        {"session": sess(), "command": {"running": False, "exit": 0, "output": "ok"}},
        NOW,
    )
    assert a["action"] == "done" and a["detail"]["output"] == "ok"
    a = F.next_action(
        f,
        {"session": sess(), "command": {"running": False, "exit": 2, "output": "boom"}},
        NOW,
    )
    assert a["action"] == "fail" and a["reason"] == "exited 2: boom"
    # Restarted mid-command: no job → run it again.
    assert (
        F.next_action(f, {"session": sess(), "command": None}, NOW)["action"] == "run"
    )


def test_ticket_step_skips_without_a_ticket_and_runs_with_one():
    f = fly(step("ticket", comment="hi"))
    a = F.next_action(f, {}, NOW)
    assert a["action"] == "advance"
    f = F.apply(f, a, NOW)
    assert f["state"] == "done" and f["step_states"]["s1"]["state"] == "skipped"
    g = fly(
        step("ticket"),
        session="t2",
        subject={"kind": "ticket", "source": "sc", "id": "5"},
    )
    assert F.next_action(g, {}, NOW)["action"] == "run"


def test_notify_step_runs_without_a_session():
    f = fly(step("notify", text="hi"), session="")
    assert F.next_action(f, {}, NOW)["action"] == "run"


# --------------------------------------------------------------------------- #
# on_fail
# --------------------------------------------------------------------------- #
def _failing(on_fail):
    f = run_step(
        fly(step("checks", on_fail=on_fail), step("notify"), session="s-" + on_fail)
    )
    return f, F.next_action(
        f, {"session": sess(), "checks": {"verdict": "failed"}}, NOW
    )


def test_on_fail_halt():
    f, a = _failing("halt")
    assert a["then"] == "halt"
    f = F.apply(f, a, NOW)
    assert f["state"] == "halted" and f["reason"].startswith("failing checks")
    assert [h["event"] for h in f["history"][-2:]] == ["failed", "halted"]


def test_on_fail_skip_moves_on_marking_the_step_failed():
    f, a = _failing("skip")
    f = F.apply(f, a, NOW)
    assert f["cursor"] == 1 and f["state"] == "running"
    assert f["step_states"]["s1"]["state"] == "failed"


def test_on_fail_you_parks_with_the_failure_text():
    f, a = _failing("you")
    f = F.apply(f, a, NOW)
    assert f["state"] == "waiting_you"
    assert F.you_text(f)[0].startswith("CI checks failed: failing checks")
    f = F.op_done(f, "s1", now=NOW)
    assert f["cursor"] == 1


def test_on_fail_agent_hands_off_retries_then_halts():
    f, a = _failing("agent")
    assert a["then"] == "agent"
    f = F.apply(f, a, NOW)
    ss = f["step_states"]["s1"]
    assert (
        ss["rounds"] == 1 and ss["detail"]["phase"] == "fix" and f["state"] == "running"
    )
    # Waits for the fix turn, then re-runs the step.
    f = F.apply(
        f, F.next_action(f, {"session": sess(activity="working")}, NOW + 1), NOW + 1
    )
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW + 2), NOW + 2)
    a = F.next_action(f, {"session": sess()}, NOW + 40)
    assert a["action"] == "run" and a["retry"]
    f = F.apply(f, a, NOW + 40)
    # The retry keeps only the fix it came from, over (docs/vision/fixwire.md).
    d1 = f["step_states"]["s1"]["detail"]
    assert set(d1) == {"fix"} and d1["fix"]["active"] is False
    assert f["step_states"]["s1"]["rounds"] == 1
    f["step_states"]["s1"]["rounds"] = F.MAX_FIX_ROUNDS
    a = F.next_action(f, {"session": sess(), "checks": {"verdict": "failed"}}, NOW + 50)
    assert a["then"] == "halt" and "after 2 fix rounds" in a["reason"]
    # No session to hand to: halt.
    g = copy.deepcopy(f)
    g["step_states"]["s1"]["rounds"] = 0
    a = F.next_action(g, {"session": {"present": False, "pending": False}}, NOW)
    assert a["action"] == "wait"
    assert F.fail_action(g, "x", {"session": {"present": False}})["then"] == "halt"


# --------------------------------------------------------------------------- #
# Operations + restart + store mechanics
# --------------------------------------------------------------------------- #
def test_skip_retry_jump_pause_resume_cancel():
    f = fly(step("notify"), step("checks"), step("wait"), step("notify"))
    f = F.op_skip(f, "s3", now=NOW)  # ahead: marked, cursor unchanged
    assert f["cursor"] == 0 and f["step_states"]["s3"]["state"] == "skipped"
    f = F.op_skip(f, "s1", now=NOW)
    assert f["cursor"] == 1
    f = F.apply(f, {"action": "fail", "reason": "red", "then": "halt"}, NOW)
    assert f["state"] == "halted"
    f = F.op_retry(f, "s2", now=NOW)
    assert f["state"] == "running" and f["step_states"]["s2"]["state"] == "pending"
    f = F.op_jump(f, "s4", now=NOW)
    assert f["cursor"] == 3 and f["step_states"]["s2"]["state"] == "skipped"
    f = F.op_jump(f, "s2", now=NOW)
    assert f["cursor"] == 1 and all(
        f["step_states"][s]["state"] == "pending" for s in ("s2", "s3", "s4")
    )
    f = F.op_pause(f, now=NOW)
    assert f["state"] == "paused" and f["reason"] == "" and "paused" not in f
    assert f["history"][-1]["event"] == "paused"
    assert F.next_action(f, {"session": sess()}, NOW)["action"] == "wait"
    assert F.op_pause(f, now=NOW)["state"] == "paused"  # twice: a no-op
    f = F.op_resume(f, now=NOW)
    assert f["state"] == "running" and f["history"][-1]["event"] == "resumed"
    f = F.op_cancel(f, now=NOW)
    assert f["state"] == "cancelled" and f["finished"] == NOW
    with pytest.raises(F.FlightError) as err:
        F.op_resume(f, now=NOW)
    assert err.value.error == "finished"


def test_resume_reruns_a_failed_step_and_restores_waiting_you():
    f = run_step(fly(step("checks"), session="r1"))
    f = F.apply(f, {"action": "fail", "reason": "x", "then": "halt"}, NOW)
    f = F.op_resume(f, now=NOW)
    assert f["step_states"]["s1"]["state"] == "pending" and f["state"] == "running"
    g = fly(step("you", text="t"), session="r2")
    g = F.apply(g, F.next_action(g, {}, NOW), NOW)
    g = F.op_resume(F.op_pause(g, now=NOW), now=NOW)
    assert g["state"] == "waiting_you"


def test_restart_reconciles_from_the_stored_cursor(_store):
    f = fly(
        step("agent"),
        step("ship", lane="commit"),
        step("ship", lane="push"),
        attach=True,
    )
    f = run_step(f)
    F.mutate(f["id"], lambda x: x.update(f))
    # A "new server": everything re-read from disk.
    again = F.get(f["id"])
    assert again["cursor"] == 1 and again["step_states"]["s2"]["state"] == "running"
    a = F.next_action(
        again, {"session": sess(), "autopilot": ap(again, "commit", state="done")}, NOW
    )
    assert a["action"] == "done"
    again = F.apply(again, a, NOW)
    assert again["cursor"] == 2 and again["step_states"]["s3"]["state"] == "pending"
    raw = json.loads((_store / "flights.json").read_text())
    assert f["id"] in raw["flights"]


def test_normalize_is_the_migration(_store):
    _store.mkdir(parents=True, exist_ok=True)
    (_store / "flights.json").write_text(
        json.dumps(
            {
                "flights": {
                    "f_old": {
                        "plan_id": "p",
                        "steps": [{"kind": "notify"}],
                        "state": "weird",
                        "cursor": 99,
                    },
                    "f_bad": "nope",
                    "f_empty": {"steps": []},
                }
            }
        )
    )
    got = F.list_flights()
    assert [f["id"] for f in got] == ["f_old"]
    f = got[0]
    assert f["state"] == "running" and f["cursor"] == 1 and f["announced"] == []
    assert f["step_states"]["s1"] == {
        "state": "pending",
        "since": 0.0,
        "note": "",
        "detail": {},
        "rounds": 0,
        "runs": 0,
        "starts": 0,
        "repeats": [],
    }


def test_claim_lease():
    f = fly(step("notify"))
    got, took = F.claim(f["id"], "boot-a", NOW)
    assert got is not None and took
    assert F.claim(f["id"], "boot-b", NOW + 10) == (None, False)
    got, took = F.claim(f["id"], "boot-a", NOW + 20)
    assert got is not None and not took
    got, took = F.claim(f["id"], "boot-b", NOW + 20 + F.LEASE_STALE_S + 1)
    assert got is not None and took


def test_prune_respects_the_grace():
    f = fly(step("notify"), session="gone")
    assert F.prune(set(), NOW + 10) == []
    assert F.get(f["id"])["gone_since"] == NOW + 10
    assert F.prune({"gone"}, NOW + 20) == []
    assert F.get(f["id"])["gone_since"] == 0.0
    assert F.prune(set(), NOW + 100) == []
    out = F.prune(set(), NOW + 100 + F.GONE_GRACE_S + 1)
    assert [x["id"] for x in out] == [f["id"]] and out[0]["state"] == "cancelled"
    # A flight armed before its session exists keeps the arm grace from take-off.
    g = F.take_off(F.get_plan("builtin:schedule"), session="later", now=NOW + 5000)
    F.prune(set(), NOW + 5000)
    assert F.prune(set(), NOW + 5000 + F.ARM_GRACE_S - 5) == []


def test_row_dto_and_event_data():
    assert F.row_dto("nobody") is None
    f = fly(step("you", text="Approve"), step("notify"), session="row")
    f = F.mutate(f["id"], lambda x: F.apply(x, F.next_action(x, {}, NOW), NOW))
    dto = F.row_dto("row")
    assert dto == {
        "id": f["id"],
        "plan_name": "P",
        "cursor": 0,
        "total": 2,
        "state": "waiting_you",
        "reason": "",
        "step": {
            "id": "s1",
            "kind": "you",
            "title": "Check it",
            "state": "waiting_you",
            "actor": "you",
            # Why it waits (flow-polish round): the stop's own note.
            "note": "Approve",
        },
        "join": None,
        "branch": None,
        # Who started it, and (an unattended run that didn't succeed) why.
        "by": "user",
        "failure": None,
    }
    ev = F.event_data(f)
    assert set(ev) >= {
        "id",
        "plan_name",
        "session",
        "state",
        "cursor",
        "step",
        "reason",
        "detail",
    }
    assert ev["step"] == {
        "id": "s1",
        "kind": "you",
        "title": "Check it",
        "state": "waiting_you",
    }
    assert ev["detail"] == "row: Approve"
    F.mutate(f["id"], lambda x: F.op_cancel(x, now=NOW))
    assert F.row_dto("row") is None


def test_list_flights_keeps_at_most_keep_finished(monkeypatch):
    monkeypatch.setattr(F, "KEEP_FINISHED", 2)
    ids = []
    for i in range(4):
        f = fly(step("notify"), session="k%d" % i)
        F.mutate(f["id"], lambda x, i=i: F.op_cancel(x, now=NOW + i))
        ids.append(f["id"])
    fly(step("notify"), session="k9")
    kept = {f["id"] for f in F.list_flights()}
    assert ids[0] not in kept and ids[1] not in kept and ids[3] in kept


def test_paused_is_a_real_state():
    assert "paused" in F.STATES and "paused" not in F.ACTIVE
    # A paused you-step: Done ticks it off but the flight stays paused.
    f = fly(step("you", text="ok"), step("notify"), step("notify"), session="pz")
    f = F.apply(f, F.next_action(f, {}, NOW), NOW)
    f = F.op_pause(f, now=NOW)
    assert f["state"] == "paused"
    assert F.next_action(f, {}, NOW) == {"action": "wait", "note": ""}
    f = F.op_done(f, "s1", now=NOW)
    assert f["cursor"] == 1 and f["state"] == "paused"
    f = F.op_skip(f, "s2", now=NOW)
    assert f["cursor"] == 2 and f["state"] == "paused"
    # Jump / retry are a "go": the flight runs again.
    assert F.op_jump(copy.deepcopy(f), "s3", now=NOW)["state"] == "running"
    # A halted flight is not paused by Pause.
    g = run_step(fly(step("checks"), session="ph"))
    g = F.apply(g, {"action": "fail", "reason": "x", "then": "halt"}, NOW)
    assert F.op_pause(g, now=NOW)["state"] == "halted"


def test_a_paused_flight_holds_its_session_and_shows_on_the_row():
    f = fly(step("notify"), session="hold")
    F.mutate(f["id"], lambda x: F.op_pause(x, now=NOW))
    with pytest.raises(F.FlightError) as err:
        fly(step("notify"), session="hold")
    assert err.value.error == "in_flight"
    assert F.row_dto("hold")["state"] == "paused"
    assert F.event_data(F.get(f["id"]))["detail"] == "hold: paused"
    # A paused flight whose session is gone is still cancelled by prune.
    F.prune(set(), NOW)
    assert F.prune(set(), NOW + F.GONE_GRACE_S + F.ARM_GRACE_S + 1)[0]["id"] == f["id"]


def test_builtin_you_steps_carry_no_you_prefix():
    for pid in F.BUILTIN_IDS:
        for s in F.get_plan(pid)["steps"]:
            assert not s["title"].lower().startswith("you:"), (pid, s["title"])
    assert F.STEP_KINDS["you"]["default_title"] == "Check it"
    assert F.get_plan("builtin:ticket")["steps"][7]["title"] == "Approve the merge"


# --------------------------------------------------------------------------- #
# Review fixes
# --------------------------------------------------------------------------- #
def test_ship_ignores_a_persons_own_fast_track_run():
    """Review #7: only the record this flight armed (source, item, lane) is
    this step's outcome."""
    f = run_step(fly(step("ship", lane="pr"), session="own"))
    for rec in (
        {"state": "done", "source": "session", "item": "", "lane": "pr", "depth": "pr"},
        ap(f, "pr", state="done", item="f_other"),
        ap(f, "merge", state="halted", reason="x"),
    ):
        a = F.next_action(f, {"session": sess(), "autopilot": rec}, NOW)
        assert a == {
            "action": "wait",
            "note": "this session's own Fast-track is already shipping it — stop that or wait",
        }
    assert (
        F.next_action(
            f, {"session": sess(), "autopilot": ap(f, "pr", state="done")}, NOW
        )["action"]
        == "done"
    )


def test_empty_command_fails_at_start_and_never_indexes():
    """Review #8: a synced plan can carry ``command: ""`` (lenient)."""
    plan = F.put_plan(
        "p_sync",
        {"name": "x", "steps": [{"kind": "command", "config": {"command": ""}}]},
    )
    f = F.take_off(plan, session="cmd", now=NOW)
    a = F.next_action(f, {"session": sess()}, NOW)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert a["reason"] == "no command to run — edit this stop"
    # A running one (an older record) never IndexErrors either.
    f = F.apply(f, {"action": "run", "detail": {}}, NOW)
    assert (
        F.next_action(f, {"session": sess(), "command": {"running": True}}, NOW)["note"]
        == "running: the command"
    )


def test_a_performing_mark_blocks_a_second_effect_until_stale():
    """Review #1: an effect recorded as under way is never started again,
    unless its mark is so old the server that set it must have died."""
    f = fly(step("notify"), session="perf")
    f["step_states"]["s1"]["detail"]["performing"] = {"token": "t", "at": NOW}
    assert F.next_action(f, {}, NOW + 5) == {
        "action": "wait",
        "note": "running Notify me",
    }
    assert F.next_action(f, {}, NOW + F.PERFORM_STALE_S + 1)["action"] == "run"


def test_bad_start_at_is_refused_before_anything_exists():
    """Review #3 (the pure half): start_cursor validates without creating."""
    plan = plan_of(step("agent"), step("notify"))
    with pytest.raises(F.FlightError) as err:
        F.start_cursor(plan, "zz")
    assert err.value.error == "unknown_step"
    assert F.start_cursor(plan, "", attach=True) == 1
    assert F.start_cursor(plan, "s2") == 1 and F.start_cursor(plan) == 0
    assert F.list_flights() == []


def test_replaced_halted_flight_is_reported_to_the_caller():
    """Review #4: the caller gets the flight it replaced, to announce."""
    f1 = fly(step("checks"), session="rep")
    F.mutate(
        f1["id"],
        lambda f: F.apply(f, {"action": "fail", "reason": "x", "then": "halt"}, NOW),
    )
    replaced = []
    fly(step("notify"), session="rep", replaced=replaced)
    assert [r["id"] for r in replaced] == [f1["id"]]
    assert (
        replaced[0]["state"] == "cancelled"
        and replaced[0]["reason"] == "replaced by a new route"
    )


def test_the_store_is_read_once_per_change(monkeypatch):
    """Review #5: N session rows asking for_session cost one parse."""
    fly(step("notify"), session="c1")
    reads = []
    real = F._parse_flights
    monkeypatch.setattr(
        F, "_parse_flights", lambda *a, **kw: reads.append(1) or real(*a, **kw)
    )
    # As if another process had written it.
    F._CACHE["key"] = F._CACHE["digest"] = None
    assert F.for_session("c1") is not None
    assert F.for_session("nobody") is None
    assert F.row_dto("c1")["state"] == "running"
    assert F.get(F.for_session("c1")["id"])["session"] == "c1"
    assert len(reads) == 1
    # A write invalidates (and re-primes) it; what readers get is a copy.
    got = F.for_session("c1")
    got["session"] = "mutated"
    assert F.for_session("c1")["session"] == "c1"
    F.mutate(got["id"], lambda x: F.op_pause(x, now=NOW))
    assert F.for_session("c1")["state"] == "paused"
    assert len(reads) == 1


def test_builtin_ticket_step_only_comments():
    """Review #2: the built-in's ticket step comments; it moves nothing."""
    last = next(
        s for s in F.get_plan("builtin:ticket")["steps"] if s["kind"] == "ticket"
    )
    assert last["title"] == "Ticket: comment"
    assert last["config"] == {"state": "", "comment": "Merged by MindFlock"}


# --------------------------------------------------------------------------- #
# Live flights: ad-hoc steps, absorbing a fast-track, steps changed in the air
# --------------------------------------------------------------------------- #
def test_adhoc_plan_normalises_and_renumbers():
    p = F.adhoc_plan(
        [step("notify", sid="zz"), step("ship", sid="zz", lane="pr")], name="Fix it"
    )
    assert p["id"] == "adhoc" and p["name"] == "Fix it"
    assert [s["id"] for s in p["steps"]] == ["s1", "s2"]
    assert p["steps"][1]["title"] == "Open PR"
    assert p["steps"][1]["config"] == {"lane": "pr", "ask_first": False, "message": ""}
    with pytest.raises(F.PlanError) as err:
        F.adhoc_plan([step("ship", lane="moon")])
    assert err.value.field == "steps[0].config.lane"
    with pytest.raises(F.PlanError):
        F.adhoc_plan([])
    with pytest.raises(F.PlanError):
        F.adhoc_plan("notify")
    # After a plan's steps: the plan's ids stay, the given ones follow.
    base = plan_of(step("agent"), step("notify"))
    both = F.adhoc_plan([step("wait", minutes=5)], base)
    assert both["id"] == base["id"] and both["name"] == "P"
    assert [(s["id"], s["kind"]) for s in both["steps"]] == [
        ("s1", "agent"),
        ("s2", "notify"),
        ("s3", "wait"),
    ]
    with pytest.raises(F.PlanError):
        F.adhoc_plan([step("notify")] * 39, base)


def _rec(**kw):
    out = {"state": "running", "source": "session", "depth": "pr", "lane": "pr"}
    out.update(kw)
    return out


@pytest.mark.parametrize(
    "stage,lanes",
    [
        ("agent", ["commit", "push", "pr"]),
        ("", ["commit", "push", "pr"]),
        ("committed", ["push", "pr"]),
        ("pushed", ["pr"]),
        ("pr", []),
    ],
)
def test_absorb_takes_the_rungs_still_ahead(stage, lanes):
    got = F.absorb_steps(_rec(), stage)
    assert [s["config"]["lane"] for s in got] == lanes
    assert all(s["kind"] == "ship" for s in got)


def test_absorb_merge_is_never_proven_by_a_stage():
    got = F.absorb_steps(_rec(depth="merge", lane="merge"), "pr")
    assert [s["config"]["lane"] for s in got] == ["merge"]
    assert F.absorb_steps(_rec(depth="agent", lane="leave"), "") == []
    assert F.absorb_steps(None, "") == []
    # A record from before lanes: its depth is its target.
    got = F.absorb_steps(_rec(depth="push", lane=""), "committed")
    assert [s["config"]["lane"] for s in got] == ["push"]


def test_absorb_carries_ask_first_to_the_one_step_that_asks():
    # Held at commit, asking before the push.
    got = F.absorb_steps(_rec(depth="commit", ask_first=True, message="Fix"), "")
    assert [(s["config"]["lane"], s["config"]["ask_first"]) for s in got] == [
        ("commit", False),
        ("push", True),
        ("pr", False),
    ]
    assert {s["config"]["message"] for s in got} == {"Fix"}
    # A commit lane asks before the commit itself.
    got = F.absorb_steps(_rec(depth="agent", lane="commit", ask_first=True), "agent")
    assert [(s["config"]["lane"], s["config"]["ask_first"]) for s in got] == [
        ("commit", True)
    ]
    # Already approved (raised to its lane): nothing asks any more; a
    # placeholder message is not carried as if someone had typed it.
    got = F.absorb_steps(
        _rec(ask_first=True, message="Work on x", message_auto=True), ""
    )
    assert not any(s["config"]["ask_first"] for s in got)
    assert {s["config"]["message"] for s in got} == {""}


def test_with_lead_places_the_absorbed_steps_where_the_flight_starts():
    base = plan_of(step("agent"), step("ship", lane="push"), step("notify"))
    lead = F.absorb_steps(_rec(), "committed")
    plan, start_at = F.with_lead(base, lead, attach=True)
    assert [(s["id"], s["kind"]) for s in plan["steps"]] == [
        ("s1", "agent"),
        ("s4", "ship"),
        ("s5", "ship"),
        ("s2", "ship"),
        ("s3", "notify"),
    ]
    assert start_at == "s4"
    f = F.take_off(plan, session="s", attach=True, start_at=start_at, now=NOW)
    assert f["cursor"] == 1 and f["step_states"]["s1"]["state"] == "skipped"
    assert F.with_lead(base, [], "s2") == (base, "s2")
    F.note_absorbed(f, ["s4", "s5"], "pre-commit failed", now=NOW)
    assert f["history"][-1]["event"] == "added"
    assert "Push → Open PR" in f["history"][-1]["note"]
    assert "pre-commit failed" in f["history"][-1]["note"]


def test_planner_does_not_finish_with_a_step_added_after_the_cursor():
    f = fly(step("notify"))
    F.op_add_step(f, step("wait", minutes=5), now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s2"]
    # The last original step finishes: the flight goes on to the added one.
    f = F.apply(f, {"action": "done", "note": ""}, NOW)
    assert f["state"] == "running" and f["cursor"] == 1
    # A "finish" decided before the step was added never lands over it.
    g = fly(step("notify"), session="g")
    g = F.apply(g, {"action": "done", "note": ""}, NOW)
    assert g["state"] == "done"
    h = fly(step("notify"), session="h")
    h["step_states"]["s1"]["state"] = "done"
    F.op_add_step(h, step("notify"), now=NOW)
    out = F.apply(h, {"action": "finish", "note": ""}, NOW)
    assert out["state"] == "running" and out["cursor"] == 1
    assert F.next_action(out, {"session": sess()}, NOW)["action"] == "run"


def test_op_add_step_rules():
    f = fly(step("agent"), dict(step("notify"), title="Ping"), step("notify"))
    with pytest.raises(F.FlightError) as err:
        F.op_add_step(f, step("notify"), at=0, now=NOW)
    assert (err.value.status, err.value.error) == (409, "in_progress")
    with pytest.raises(F.FlightError) as err:
        F.op_add_step(f, step("notify"), at=9, now=NOW)
    assert (err.value.status, err.value.error) == (400, "bad_at")
    with pytest.raises(F.FlightError):
        F.op_add_step(f, step("notify"), at=True, now=NOW)
    with pytest.raises(F.PlanError) as perr:
        F.op_add_step(f, step("ship", lane="moon"), now=NOW)
    assert perr.value.field == "step.config.lane"
    F.op_add_step(f, step("wait", sid="s1", minutes=3), at=1, now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s4", "s2", "s3"]
    assert f["step_states"]["s4"]["state"] == "pending"
    assert f["history"][-1]["event"] == "added"
    assert f["history"][-1]["note"] == "Wait 3 min, before Ping"
    # A removed id is never handed out again.
    F.op_remove_step(f, "s4", now=NOW)
    F.op_add_step(f, step("notify"), now=NOW)
    assert f["steps"][-1]["id"] == "s5"
    # Paused and halted flights take steps (the owner tacks on past a
    # failure); finished ones refuse.
    F.op_pause(f, now=NOW)
    F.op_add_step(f, step("notify"), now=NOW)
    h = copy.deepcopy(f)
    h["state"] = "halted"
    F.op_add_step(h, step("notify"), now=NOW)
    for state in ("done", "cancelled"):
        g = copy.deepcopy(f)
        g["state"] = state
        with pytest.raises(F.FlightError) as err:
            F.op_add_step(g, step("notify"), now=NOW)
        assert (err.value.status, err.value.error) == (409, "finished")
    full = fly(*[step("notify")] * F.MAX_STEPS, session="full")
    with pytest.raises(F.FlightError) as err:
        F.op_add_step(full, step("notify"), now=NOW)
    assert err.value.error == "too_many_steps"


def test_op_edit_and_remove_only_touch_pending_steps_ahead():
    f = fly(step("agent"), step("wait", minutes=5), step("notify"))
    with pytest.raises(F.FlightError) as err:
        F.op_edit_step(f, "s1", {"title": "x"}, now=NOW)
    assert (err.value.status, err.value.error) == (409, "in_progress")
    with pytest.raises(F.FlightError) as err:
        F.op_edit_step(f, "s9", {}, now=NOW)
    assert err.value.status == 404
    F.op_edit_step(
        f,
        "s2",
        {"title": "Coffee", "config": {"minutes": 10}, "on_fail": "skip"},
        now=NOW,
    )
    s2 = f["steps"][1]
    assert (s2["id"], s2["kind"], s2["title"], s2["on_fail"]) == (
        "s2",
        "wait",
        "Coffee",
        "skip",
    )
    assert s2["config"]["minutes"] == 10
    assert f["history"][-1]["event"] == "edited"
    n = len(f["history"])
    F.op_edit_step(f, "s2", {}, now=NOW)  # nothing changes: nothing said
    assert len(f["history"]) == n
    with pytest.raises(F.PlanError) as perr:
        F.op_edit_step(f, "s2", {"on_fail": "explode"}, now=NOW)
    assert perr.value.field == "step.on_fail"
    # A step marked ahead (skipped) is no longer pending: it can't be
    # edited, but removing takes anything.
    F.op_skip(f, "s3", now=NOW)
    with pytest.raises(F.FlightError):
        F.op_edit_step(f, "s3", {"title": "x"}, now=NOW)
    F.op_remove_step(f, "s2", now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s3"]
    assert "s2" not in f["step_states"]
    assert f["history"][-1]["event"] == "removed"
    assert f["history"][-1]["note"] == "Coffee"
    assert (f["state"], f["cursor"]) == ("running", 0)
    F.op_remove_step(f, "s3", now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1"]
    # Taking the last stop out cancels the flight: nothing is left to fly.
    F.op_remove_step(f, "s1", now=NOW)
    assert (f["state"], f["reason"]) == ("cancelled", F.LAST_STOP_REMOVED)
    assert [s["id"] for s in f["steps"]] == ["s1"]


def test_step_history_events_survive_the_store():
    f = fly(step("agent"), step("notify"))
    F.mutate(f["id"], lambda x: F.op_add_step(x, step("notify"), now=NOW))
    F.mutate(f["id"], lambda x: F.op_edit_step(x, "s3", {"title": "Ping"}, now=NOW))
    F.mutate(f["id"], lambda x: F.op_remove_step(x, "s2", now=NOW))
    got = F.get(f["id"])
    assert [h["event"] for h in got["history"]][-3:] == ["added", "edited", "removed"]
    assert [s["id"] for s in got["steps"]] == ["s1", "s3"]
    assert set(got["step_states"]) == {"s1", "s3"}


def test_op_move_step_moves_pending_steps_ahead():
    f = fly(step("agent"), step("notify"), step("wait", minutes=5), step("notify"))
    f["history"].clear()
    # Backward: s4 to just after the current step (pop then insert).
    F.op_move_step(f, "s4", 1, now=NOW + 1)
    assert [s["id"] for s in f["steps"]] == ["s1", "s4", "s2", "s3"]
    assert f["updated"] == NOW + 1
    assert f["history"][-1]["event"] == "moved"
    assert f["history"][-1]["step"] == "s4"
    assert f["history"][-1]["note"].endswith(", 3 → 1")
    # Forward: the index is the step's place in the final list.
    F.op_move_step(f, "s4", 2, now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s2", "s4", "s3"]
    # Past the end clamps to the last place.
    F.op_move_step(f, "s2", 99, now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s4", "s3", "s2"]
    # The step keeps its record.
    f["step_states"]["s2"]["note"] = "kept"
    F.op_move_step(f, "s2", 1, now=NOW)
    assert f["step_states"]["s2"]["note"] == "kept"
    assert set(f["step_states"]) == {"s1", "s2", "s3", "s4"}
    # The same index (or a clamp onto it) changes nothing and says nothing.
    n, upd = len(f["history"]), f["updated"]
    F.op_move_step(f, "s3", 3, now=NOW + 9)
    F.op_move_step(f, "s3", 50, now=NOW + 9)
    assert [s["id"] for s in f["steps"]] == ["s1", "s2", "s4", "s3"]
    assert (len(f["history"]), f["updated"]) == (n, upd)


def test_op_move_step_refusals():
    f = fly(step("agent"), step("notify"), step("notify"), step("notify"))
    F.op_skip(f, "s4", now=NOW)
    for sid, at in (("s1", 2), ("s3", 0), ("s3", -1), ("s4", 1)):
        # s1 is the current step, 0 / -1 at or before it, s4 marked skipped.
        with pytest.raises(F.FlightError) as err:
            F.op_move_step(f, sid, at, now=NOW)
        assert (err.value.status, err.value.error) == (409, "in_progress")
    with pytest.raises(F.FlightError) as err:
        F.op_move_step(f, "s9", 1, now=NOW)
    assert (err.value.status, err.value.error) == (404, "unknown_step")
    for at in (None, "2", 1.0, True):
        with pytest.raises(F.PlanError) as perr:
            F.op_move_step(f, "s3", at, now=NOW)
        assert perr.value.field == "at"
    for state in ("done", "cancelled"):
        g = copy.deepcopy(f)
        g["state"] = state
        with pytest.raises(F.FlightError) as err:
            F.op_move_step(g, "s3", 1, now=NOW)
        assert (err.value.status, err.value.error) == (409, "finished")
    # Paused (and halted) flights take moves.
    F.op_pause(f, now=NOW)
    F.op_move_step(f, "s3", 1, now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s1", "s3", "s2", "s4"]


def test_planner_carries_on_at_the_same_step_after_a_move():
    f = fly(step("you", text="Approve"), step("notify"), step("wait", minutes=5))
    before = F.next_action(f, {"session": sess()}, NOW)
    F.op_move_step(f, "s3", 1, now=NOW)
    assert f["cursor"] == 0 and f["steps"][0]["id"] == "s1"
    assert F.next_action(f, {"session": sess()}, NOW) == before
    f = F.apply(f, before, NOW)
    assert f["step_states"]["s1"]["state"] == "waiting_you"
    # Done on the current step goes on to the moved one first.
    F.op_done(f, "s1", now=NOW)
    assert f["cursor"] == 1 and f["steps"][f["cursor"]]["id"] == "s3"


# --------------------------------------------------------------------------- #
# Halt points
# --------------------------------------------------------------------------- #
def hfly(*steps):
    """A flight on a session of its own (one flight per session)."""
    hfly.n = getattr(hfly, "n", 0) + 1
    return fly(*steps, session="h%d" % hfly.n)


def test_halt_is_an_optional_bool_on_a_step():
    p = plan_of(step("notify"), dict(step("notify"), halt=True))
    assert "halt" not in p["steps"][0] and p["steps"][1]["halt"] is True
    assert "halt" not in F.normalize_step(dict(step("notify"), halt=False))
    with pytest.raises(F.PlanError) as err:
        F.normalize_step(dict(step("notify"), halt="yes"))
    assert err.value.field == "steps[0].halt"
    # Lenient (a stored file): coerced, never dropped.
    assert F.normalize_step(dict(step("notify"), halt="yes"), strict=False)["halt"]
    assert "halted_at" in F.HISTORY_EVENTS


def test_the_flight_pauses_when_it_reaches_a_halt_point():
    f = hfly(step("notify"), dict(step("notify"), halt=True), step("notify"))
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW), NOW)  # run s1
    f = F.apply(f, {"action": "done", "note": ""}, NOW)
    assert f["cursor"] == 1
    assert (f["state"], f["reason"]) == ("paused", F.HALT_POINT)
    ss = f["step_states"]["s2"]
    assert ss["state"] == "pending" and ss["detail"] == {"halt_hit": True}
    assert f["history"][-1]["event"] == "halted_at"
    assert F.event_data(f)["detail"].endswith(
        ": paused before Notify me — your halt point"
    )
    # Paused: nothing runs.
    assert F.next_action(f, {"session": sess()}, NOW)["action"] == "wait"
    # Resume carries on INTO the step and does not stop there again.
    f = F.op_resume(f, now=NOW)
    assert (f["state"], f["reason"]) == ("running", "")
    f = run_step(f)
    assert f["step_states"]["s2"]["state"] == "running"
    assert f["step_states"]["s2"]["detail"]["halt_hit"] is True


def test_a_halt_point_at_take_off_or_set_on_the_current_step_holds_first():
    f = hfly(dict(step("notify"), halt=True), step("notify"))
    a = F.next_action(f, {"session": sess()}, NOW)
    assert a["action"] == "hold"
    f = F.apply(f, a, NOW)
    assert (f["state"], f["reason"], f["cursor"]) == ("paused", F.HALT_POINT, 0)
    # A halt point on a "you" step holds before it parks on you.
    g = hfly(step("notify"), dict(step("you", text="t"), halt=True))
    g = F.apply(g, F.next_action(g, {"session": sess()}, NOW), NOW)
    g = F.apply(g, {"action": "done", "note": ""}, NOW)
    assert g["state"] == "paused" and g["step_states"]["s2"]["state"] == "pending"
    g = F.op_resume(g, now=NOW)
    assert F.next_action(g, {"session": sess()}, NOW)["action"] == "you"


def test_halt_points_are_marked_and_cleared_on_the_line():
    f = hfly(step("notify"), step("notify"), step("notify"))
    # A pending step ahead: halt alone, or with the other fields.
    f = F.op_edit_step(f, "s2", {"halt": True}, now=NOW)
    assert f["steps"][1]["halt"] is True
    assert f["history"][-1]["note"] == "Notify me: halt point set"
    f = F.op_edit_step(f, "s3", {"halt": True, "title": "Ping"}, now=NOW)
    assert f["steps"][2] == dict(f["steps"][2], halt=True, title="Ping")
    # The current step takes halt alone; a title there is still in progress.
    f = F.op_edit_step(f, "s1", {"halt": True}, now=NOW)
    assert f["steps"][0]["halt"] is True
    with pytest.raises(F.FlightError) as err:
        F.op_edit_step(f, "s1", {"halt": False, "title": "x"}, now=NOW)
    assert err.value.error == "in_progress"
    # Paused at the point: clearing it un-marks the stop, the flight stays put.
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW), NOW)
    assert f["state"] == "paused"
    f = F.op_edit_step(f, "s1", {"halt": False}, now=NOW)
    assert "halt" not in f["steps"][0] and f["state"] == "paused"
    assert f["history"][-1]["note"] == "Notify me: halt point cleared"
    f = F.op_edit_step(f, "s1", {"halt": False}, now=NOW)  # again: nothing said
    assert f["history"][-1]["note"] == "Notify me: halt point cleared"
    # A step behind the flight has flown.
    f = F.op_resume(f, now=NOW)
    f = F.apply(F.apply(f, F.next_action(f, {}, NOW), NOW), {"action": "done"}, NOW)
    with pytest.raises(F.FlightError) as err:
        F.op_edit_step(f, "s1", {"halt": True}, now=NOW)
    assert (err.value.error, err.value.status) == ("in_progress", 409)
    with pytest.raises(F.PlanError) as perr:
        F.op_edit_step(f, "s3", {"halt": 1}, now=NOW)
    assert perr.value.field == "step.halt"


def test_a_halt_point_on_a_halted_flight_can_still_be_set():
    f = run_step(hfly(step("checks"), step("notify")))
    f = F.apply(f, {"action": "fail", "reason": "red", "then": "halt"}, NOW)
    assert f["state"] == "halted"
    f = F.op_edit_step(f, "s2", {"halt": True}, now=NOW)
    assert f["steps"][1]["halt"] is True
    # A halted flight's pending steps change too (round 12: the owner fixes
    # the line up before Retry / Skip).
    f = F.op_edit_step(f, "s2", {"title": "x"}, now=NOW)
    assert f["steps"][1]["title"] == "x"


def test_go_actions_let_a_halt_point_through():
    # Retry of a failed halt-point step does not stop at it again.
    f = hfly(dict(step("checks"), halt=True))
    f = F.apply(f, F.next_action(f, {"session": sess()}, NOW), NOW)
    f = run_step(F.op_resume(f, now=NOW))
    f = F.apply(f, {"action": "fail", "reason": "red", "then": "halt"}, NOW)
    f = F.op_retry(f, "s1", now=NOW)
    assert F.next_action(f, {"session": sess()}, NOW)["action"] == "run"
    # A jump onto a halt point flies it; the ones after it are armed again.
    g = hfly(
        step("notify"), dict(step("notify"), halt=True), dict(step("notify"), halt=True)
    )
    g = F.op_jump(g, "s2", now=NOW)
    assert F.next_action(g, {"session": sess()}, NOW)["action"] == "run"
    g = F.apply(F.apply(g, F.next_action(g, {}, NOW), NOW), {"action": "done"}, NOW)
    assert (g["cursor"], g["state"]) == (2, "paused")
    # Done on a paused flight that lands on a halt point keeps it paused there.
    h = hfly(step("you", text="t"), dict(step("notify"), halt=True))
    h = F.apply(h, F.next_action(h, {}, NOW), NOW)
    h = F.op_done(F.op_pause(h, now=NOW), "s1", now=NOW)
    assert (h["cursor"], h["state"], h["reason"]) == (1, "paused", F.HALT_POINT)
    assert h["step_states"]["s2"]["detail"]["halt_hit"] is True


# --------------------------------------------------------------------------- #
# Removing the stop that is flying (round 11)
# --------------------------------------------------------------------------- #
def test_removing_the_flying_stop_pauses_right_before_the_next():
    f = fly(step("agent"), dict(step("notify"), title="Ping"), step("wait", minutes=2))
    f = run_step(f)
    F.op_remove_step(f, "s1", now=NOW + 1)
    assert [s["id"] for s in f["steps"]] == ["s2", "s3"]
    assert (f["state"], f["reason"], f["cursor"]) == ("paused", "stop removed", 0)
    assert "s1" not in f["step_states"]
    h = f["history"][-1]
    assert (h["event"], h["step"]) == ("removed", "s1")
    assert (
        h["note"] == "removed %s while it flew" % F.STEP_KINDS["agent"]["default_title"]
    )
    # Paused: the planner does nothing; Resume carries on into s2.
    assert F.next_action(f, {"session": sess()}, NOW + 2)["action"] == "wait"
    F.op_resume(f, now=NOW + 2)
    assert f["state"] == "running"
    assert F.next_action(f, {"session": sess()}, NOW + 2)["action"] == "run"


def test_removing_the_last_flying_stop_then_resume_lands():
    f = fly(step("notify"), step("you", text="Approve"))
    F.op_skip(f, "s1", now=NOW)
    f = F.apply(f, F.next_action(f, {}, NOW), NOW)
    assert f["state"] == "waiting_you" and f["cursor"] == 1
    F.op_remove_step(f, "s2", now=NOW)
    assert (f["state"], f["cursor"], len(f["steps"])) == ("paused", 1, 1)
    assert F.next_action(f, {}, NOW)["action"] == "wait"
    # The store keeps a cursor at the end.
    g = F.mutate(f["id"], lambda x: x.update(copy.deepcopy(f)))
    assert g["cursor"] == 1 and g["state"] == "paused"
    F.op_resume(g, now=NOW + 1)
    assert g["state"] == "done"


def test_removing_a_flown_stop_shifts_the_cursor():
    f = fly(step("notify"), step("notify"), step("wait", minutes=1))
    F.op_skip(f, "s1", now=NOW)
    F.op_skip(f, "s2", now=NOW)
    assert f["cursor"] == 2
    F.op_remove_step(f, "s1", now=NOW)
    assert (f["state"], f["cursor"]) == ("running", 1)
    assert f["steps"][f["cursor"]]["id"] == "s3"
    assert f["history"][-1]["note"] == "Notify me"


def test_removing_a_halted_stop_pauses_and_halt_points_still_count():
    # (halt is the stop's own field, not an option of its config)
    f = fly(step("command", command="false"), dict(step("notify"), halt=True))
    f = F.apply(f, {"action": "fail", "then": "halt", "reason": "exit 1"}, NOW)
    assert f["state"] == "halted"
    F.op_remove_step(f, "s1", now=NOW)
    assert (f["state"], f["reason"], f["cursor"]) == ("paused", "stop removed", 0)
    # Resume lets the next stop's halt point through (the flight already sits
    # right before it), as Resume always does.
    F.op_resume(f, now=NOW)
    assert f["state"] == "running"
    assert F.next_action(f, {"session": sess()}, NOW)["action"] == "run"


def test_a_paused_flight_takes_a_step_back_at_its_cursor():
    """Undo of a removed flying stop: re-added at the cursor it flies first."""
    f = fly(step("agent"), step("notify"))
    F.op_remove_step(f, "s1", now=NOW)
    F.op_add_step(f, step("agent"), at=0, now=NOW)
    assert [s["id"] for s in f["steps"]] == ["s3", "s2"] and f["cursor"] == 0
    F.op_resume(f, now=NOW)
    assert F.next_action(f, {"session": sess()}, NOW)["action"] == "run"
    # A running flight still refuses the cursor.
    with pytest.raises(F.FlightError) as err:
        F.op_add_step(f, step("notify"), at=0, now=NOW)
    assert err.value.error == "in_progress"
    # Paused at the end: at == len(steps) is the cursor.
    g = fly(step("notify"), step("notify"), session="t")
    F.op_skip(g, "s1", now=NOW)
    F.op_remove_step(g, "s2", now=NOW)
    assert (g["cursor"], len(g["steps"]), g["state"]) == (1, 1, "paused")
    F.op_add_step(g, step("wait", minutes=1), at=1, now=NOW)
    assert F._current(g)["id"] == "s3"


def test_finished_flights_remove_nothing():
    f = fly(step("notify"), step("notify"))
    F.op_cancel(f, now=NOW)
    with pytest.raises(F.FlightError) as err:
        F.op_remove_step(f, "s2", now=NOW)
    assert err.value.error == "finished"


def test_a_finish_says_how_it_ended_and_names_a_skipped_failure():
    """Day-two audit: every finish rang "Route finished" (halted and
    cancelled too), and a failed stop set to move on read as a plain
    "finished"."""
    from backend.web.addons import notify

    f = fly(
        step("notify", "s1"), step("checks", "s2", on_fail="skip"), step("notify", "s3")
    )

    def ended(state, reason="", cursor=2, moved=True):
        def fn(x):
            x["state"], x["reason"], x["cursor"] = state, reason, cursor
            x["step_states"]["s1"] = {"state": "done", "detail": {}}
            x["step_states"]["s2"] = {"state": "failed", "detail": {"moved_on": moved}}

        return F.mutate(f["id"], fn)

    done = F.event_data(ended("done"))
    assert done["title"].startswith("Route finished; ")
    assert done["detail"].startswith("P finished; ")
    assert done["detail"].endswith(" failed and was skipped")
    ci = next(s["title"] for s in ended("done")["steps"] if s["id"] == "s2")
    assert F.skipped_failures(ended("done")) == [ci]
    assert done["detail"] == "P finished; %s failed and was skipped" % ci
    assert done["title"] == "Route finished; %s failed and was skipped" % ci
    clean = F.mutate(f["id"], lambda x: x["step_states"].pop("s2"))
    assert F.event_data(clean)["detail"] == "P finished"
    assert F.event_data(clean)["title"] == "Route finished"
    halted = F.event_data(ended("halted", cursor=1, moved=False))
    at = F.step_view(ended("halted", cursor=1, moved=False))["title"]
    assert halted["title"] == "Route stopped at %s" % at
    assert halted["detail"].startswith("P: stopped at ")
    assert F.event_data(ended("halted", "CI failed", moved=False))["detail"] == (
        "P: CI failed"
    )
    stopped = F.event_data(ended("cancelled"))
    assert stopped["title"].startswith("Route stopped at ")
    assert stopped["detail"] == "P: stopped"
    # Unfinished flights carry no headline of their own.
    assert "title" not in F.event_data(ended("running", moved=False))
    # The push takes the headline from the event.
    rule = next(r for r in notify.NOTIFY_RULES if r["id"] == "flight_finished")
    env = {"session": "s", "data": halted}
    assert notify._fill(rule["title"], env) == halted["title"]
