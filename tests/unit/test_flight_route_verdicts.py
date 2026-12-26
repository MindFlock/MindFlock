"""A stop that finished is never judged failed and repeated on a misread
(docs/flights.md "A stop never repeats silently").

The owner's report: "security review or some step in route would complete
successfully but it would be considered a failure and keep repeating". What
is pinned here:

* a clean review said in the reviewer's own words ("No security
  vulnerabilities found") is a pass, not "1 finding" handed to the agent;
* a result that is neither "No findings" nor a list is NOT a finding and not
  a pass: the route parks on the person (count it as passed, run it again,
  or stop) — nothing goes to the agent, no round is spent;
* a reviewer that reports its findings with the status "failed" gave a
  verdict: it is not "did not finish", asked again three times;
* a failure nothing the agent did caused (checks that can't be read, a PR
  out of review rounds) is never handed to the agent to "fix";
* every start of a stop is counted on the stored record and capped in one
  place (``flights.bounded``), whatever asks for it and across a restart;
* every start after the first records why (``repeats``).
"""

import copy
import json

import pytest

from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core.flight_kinds import review as R

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "autopilot.json"))
    R._FINISHED.clear()
    yield
    R._FINISHED.clear()


def sess(**kw):
    return dict({"present": True, "status": "running", "activity": "idle"}, **kw)


def fly(kind="review", on_fail=None, session="s", **config):
    st = {"kind": kind, "config": config}
    if on_fail:
        st["on_fail"] = on_fail
    plan = F.save_plan({"name": "P", "steps": [st, {"kind": "notify"}]}, now=NOW)
    return F.take_off(plan, session=session, now=NOW)


def go(f, obs, now):
    a = F.next_action(f, obs, now)
    F.apply(f, a, now)
    return a


def spawn(f, title, now):
    """Start the review stop the way the driver does: the run, then the
    reviewer ``title`` recorded on it."""
    a = F.next_action(f, {"session": sess()}, now)
    assert a["action"] == "run", a
    F.apply(f, dict(a, detail=dict(a.get("detail") or {}, children=[title])), now)
    return a


def report(text, status="done", title="review-1"):
    entry = {
        "title": title,
        "state": "failed" if status == "failed" else "done",
        "report": {"id": "m1", "status": status, "summary": text, "ts": NOW + 5},
    }
    return {"entry": entry, "text": text, "report": True, "closed": "deleted"}


def reply(text, title="review-1"):
    return {
        "entry": {"title": title, "state": "done"},
        "text": "",
        "report": False,
        "reply": text,
        "closed": "deleted",
    }


def ss_of(f):
    return f["step_states"][f["steps"][0]["id"]]


# --------------------------------------------------------------------------- #
# Cause 1: a clean review in the reviewer's own words was "1 finding"
# --------------------------------------------------------------------------- #
CLEAN = [
    "No security vulnerabilities found.",
    "Security review complete. No findings.",
    "Security review of the diff against main: no exploitable vulnerabilities "
    "found. Reviewed 4 files; no tests were run. Open issues: none.",
    "Reviewed the diff (4 files). No security issues found.",
    "No blocking findings.",
    "No issues found in the diff. Tests: none run.",
    "0 findings",
    "Nothing to report.",
    "No findings. I did not run the tests, but the change is small.",
    "Review complete: no blocking issues.\nDetails:\n1. checked auth\n"
    "2. checked injection",
]


@pytest.mark.parametrize("text", CLEAN)
def test_a_clean_review_in_the_reviewers_own_words_passes(text):
    assert R.parse_findings(text) == (0, "")
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    a = go(f, {"session": sess(), "review": report(text)}, NOW + 10)
    assert a["action"] == "done", a
    assert ss_of(f)["rounds"] == 0 and f["cursor"] == 1
    assert not any("handed to the agent" in h["note"] for h in f["history"])


#: What must NOT read as clean: a qualified "no", one taken back, or a "no"
#: about something else next to a finding in prose.
NOT_CLEAN = [
    "No critical issues.",
    "No findings, but the token is logged in b.py.",
    "No issues with the tests. The upload handler never checks the path.",
    "No problems running the suite. The handler leaks the token.",
    "No findings\n1. a.py:3 — off by one",
    "the lock is never released",
]


@pytest.mark.parametrize("text", NOT_CLEAN)
def test_a_qualified_or_contradicted_no_is_never_a_pass(text):
    assert R.parse_findings(text) is None


def test_a_numbered_list_is_still_findings():
    text = "Two problems.\n1. a.py:3 — off by one\n2. b.py:9 — None deref"
    assert R.parse_findings(text) == (2, text)
    # A list wins over a reassuring sentence beside it.
    text = "No issues found in auth.\n1. b.py:9 — the token is logged"
    assert R.parse_findings(text) == (1, text)


# --------------------------------------------------------------------------- #
# Cause 2: a result nobody could read was a finding, fixed and reviewed again
# --------------------------------------------------------------------------- #
def test_an_unreadable_result_asks_the_person_and_spends_no_round():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    said = "I went through the change and wrote my notes in REVIEW.md."
    a = go(f, {"session": sess(), "review": report(said)}, NOW + 10)
    assert a["action"] == "you"
    assert a["note"] == "Security review finished but its result could not be read"
    ss = ss_of(f)
    assert ss["state"] == "waiting_you" and f["state"] == "waiting_you"
    assert ss["detail"]["ask"] == "unread" and ss["detail"]["said"] == said
    assert ss["rounds"] == 0
    assert not any("handed to the agent" in h["note"] for h in f["history"])
    assert F.you_text(f) == (
        "Security review finished but its result could not be read",
        [],
    )
    # It stays parked: the next pass changes nothing and starts nothing.
    again = F.next_action(f, {"session": sess()}, NOW + 60)
    assert again["action"] == "wait"


def test_done_on_an_unreadable_result_counts_it_as_passed_and_says_so():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    go(f, {"session": sess(), "review": report("see my notes")}, NOW + 10)
    F.op_done(f, f["steps"][0]["id"], now=NOW + 20)
    ss = ss_of(f)
    assert ss["state"] == "done" and f["cursor"] == 1
    assert ss["note"] == "counted as passed by you — its result could not be read"
    assert ss["detail"]["receipt"] == "counted as passed by you"


def test_retry_on_an_unreadable_result_runs_it_again_and_says_why():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    go(f, {"session": sess(), "review": report("see my notes")}, NOW + 10)
    F.op_retry(f, f["steps"][0]["id"], now=NOW + 20)
    assert ss_of(f)["state"] == "pending" and f["state"] == "running"
    spawn(f, "review-2", NOW + 21)
    ss = ss_of(f)
    assert ss["starts"] == 2 and ss["runs"] == 1
    assert [r["why"] for r in ss["repeats"]] == [
        "you ran it again — its result could not be read"
    ]


def test_send_it_to_the_agent_hands_what_it_said_over_as_findings():
    """The reviewer wrote real findings as prose: the person can send them
    to the agent. It counts a round, as findings the route read would."""
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    said = "The token is logged in plain text in auth.py; hash it first."
    go(f, {"session": sess(), "review": report(said)}, NOW + 10)
    sid = f["steps"][0]["id"]
    F.op_fix(f, sid, now=NOW + 20)
    ss = ss_of(f)
    assert ss["state"] == "running" and f["state"] == "running"
    assert ss["rounds"] == 1 and ss["runs"] == 0
    assert ss["detail"]["phase"] == "fix"
    assert ss["detail"]["reason"] == "the reviewer reported:\n" + said
    assert "ask" not in ss["detail"] and "said" not in ss["detail"]
    # The next review follows these up, like numbered findings.
    assert ss["detail"]["followup"]["findings"] == said
    assert f["history"][-1]["note"] == "you sent what it said to the agent as findings"


def test_send_it_to_the_agent_needs_something_said_and_an_unread_ask():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    sid = f["steps"][0]["id"]
    with pytest.raises(F.FlightError) as e:  # still running: nothing to send
        F.op_fix(f, sid, now=NOW + 5)
    assert e.value.error == "not_failed"
    go(f, {"session": sess(), "review": report("see my notes")}, NOW + 10)
    ss_of(f)["detail"]["said"] = "  "
    with pytest.raises(F.FlightError):
        F.op_fix(f, sid, now=NOW + 20)
    assert ss_of(f)["state"] == "waiting_you" and ss_of(f)["rounds"] == 0


def test_an_unreadable_result_never_fails_a_stop_whose_findings_do_not_block():
    f = fly(block=False)
    spawn(f, "review-1", NOW)
    a = go(f, {"session": sess(), "review": report("see my notes")}, NOW + 10)
    assert a["action"] == "done"
    assert ss_of(f)["detail"]["receipt"] == "result not read"


# --------------------------------------------------------------------------- #
# Cause 3: findings reported with the status "failed" were "did not finish"
# --------------------------------------------------------------------------- #
def test_findings_reported_as_failed_are_a_verdict_not_a_reviewer_to_replace():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    text = "1. api.py:40 — the shell command is built from the request body"
    a = go(f, {"session": sess(), "review": report(text, "failed")}, NOW + 10)
    assert a["action"] == "fail" and a["then"] == "agent"
    assert a["reason"].startswith("the security review has 1 finding:")
    assert "reasks" not in ss_of(f)["detail"]


def test_a_failed_report_with_no_findings_is_still_a_reviewer_that_could_not():
    f = fly(on_fail="agent")
    spawn(f, "review-1", NOW)
    a = F.next_action(
        f, {"session": sess(), "review": report("git diff failed", "failed")}, NOW + 9
    )
    assert a["action"] == "run"
    assert a["note"] == (
        "the reviewer reported it could not finish: git diff failed — asking "
        "another reviewer"
    )


# --------------------------------------------------------------------------- #
# Cause 4: a last reply with a clean verdict and a list of what was checked
# --------------------------------------------------------------------------- #
def test_a_reply_that_lists_what_it_checked_is_not_findings():
    text = "No findings.\n\nWhat I checked:\n1. auth\n2. injection"
    assert R.parse_reply(text) is None  # before: (2, "1. auth\n2. injection")
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    a = go(f, {"session": sess(), "review": reply(text)}, NOW + 10)
    assert a["action"] == "you" and ss_of(f)["detail"]["ask"] == "unread"


def test_a_reply_that_ends_clean_in_its_own_words_passes():
    text = "I read the diff and the code around it.\nNo security vulnerabilities found."
    assert R.parse_reply(text) == (0, "")
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    a = go(f, {"session": sess(), "review": reply(text)}, NOW + 10)
    # Before: "ended without a report", three reviewers, then a halt.
    assert a["action"] == "done"
    # Only at its end: a reassuring line early in a long reply decides nothing.
    early = "No issues found so far.\n" + "\n".join("line %d" % i for i in range(9))
    assert R.parse_reply(early) is None


# --------------------------------------------------------------------------- #
# Cause 5: a failure the agent cannot fix was handed to it, then run again
# --------------------------------------------------------------------------- #
def _running(kind, **config):
    f = fly(kind=kind, on_fail="agent", **config)
    a = F.next_action(f, {"session": sess()}, NOW)
    assert a["action"] == "run", a
    F.apply(f, a, NOW)
    return f


def test_checks_that_cannot_be_read_are_never_the_agents_to_fix():
    f = _running("checks")
    obs = {"session": sess(), "checks": {"verdict": "unknown", "why": "no token"}}
    assert go(f, obs, NOW + 1)["action"] == "wait"
    a = go(f, obs, NOW + 1 + F.CHECKS_UNKNOWN_FAIL_S)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert f["state"] == "halted" and ss_of(f)["rounds"] == 0


def test_a_pr_out_of_review_rounds_is_not_started_over_by_a_fix_round():
    f = _running("reviews", max_rounds=1)
    ss = ss_of(f)
    ss["detail"].update(phase="watch", seeded=True, seen=["c:1"], review_rounds=1)
    obs = {
        "session": sess(pr_url="https://github.com/o/r/pull/1"),
        "reviews": {"ids": ["c:1", "c:2"]},
    }
    a = go(f, obs, NOW + 5)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert "needs a human review" in a["reason"]
    assert ss_of(f)["rounds"] == 0


# --------------------------------------------------------------------------- #
# The cap: one place, every kind, across a restart
# --------------------------------------------------------------------------- #
def _restart(f):
    """The flight as the next server run reads it from the store."""
    return F._normalize_flight(f["id"], json.loads(json.dumps(f)))


def test_a_stop_that_keeps_starting_again_is_stopped_and_says_why():
    f = fly(kind="command", command="make check")
    limit = F.run_limit(f["steps"][0])
    lost = {"session": sess(), "command": None}  # its job record is gone
    for k in range(limit):
        a = go(f, lost, NOW + k)
        assert a["action"] == "run", (k, a)
        f = _restart(f)  # the count is on the stored record
    assert ss_of(f)["runs"] == limit
    a = go(f, lost, NOW + limit)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert a["reason"] == (
        "Run a command was started %d times without finishing — the route "
        "stopped here so it can't go round again. Last time: running the "
        "command again (it was interrupted)" % limit
    )
    assert f["state"] == "halted" and f["reason"] == a["reason"]
    # Each start after the first said why.
    assert [r["run"] for r in ss_of(f)["repeats"]] == list(range(2, limit + 1))
    assert {r["why"] for r in ss_of(f)["repeats"]} == {
        "running the command again (it was interrupted)"
    }
    # A person's Retry is a fresh go; what ran before stays on the stop.
    F.op_retry(f, f["steps"][0]["id"], now=NOW + 100)
    assert ss_of(f)["runs"] == 0 and len(ss_of(f)["repeats"]) == limit - 1
    assert go(f, {"session": sess()}, NOW + 101)["action"] == "run"
    assert ss_of(f)["repeats"][-1]["why"].startswith("you pressed Run it again after: ")


def test_the_cap_holds_whatever_on_fail_says():
    f = fly(kind="command", on_fail="skip", command="make check")
    ss_of(f)["runs"] = F.run_limit(f["steps"][0])
    ss_of(f)["state"] = "running"
    a = go(f, {"session": sess(), "command": None}, NOW + 1)
    assert a["action"] == "fail" and a["then"] == "halt" and f["state"] == "halted"


def test_a_review_within_its_rounds_and_reasks_never_meets_the_cap():
    """The most a review stop legitimately starts: once, once after each fix
    round, and ``MAX_REASKS`` re-asks."""
    for rounds in (1, R.DEFAULT_ROUNDS, R.MAX_ROUNDS):
        f = fly(on_fail="agent", session="s%d" % rounds, rounds=rounds)
        most = 1 + rounds + R.MAX_REASKS
        assert most <= F.run_limit(f["steps"][0])


def test_a_review_that_would_go_round_past_the_cap_halts():
    f = fly(on_fail="agent", mode="security", rounds=1)
    limit = F.run_limit(f["steps"][0])
    spawn(f, "review-1", NOW)
    ss_of(f)["runs"] = limit  # as if earlier starts had been counted
    gone = {"entry": {"title": "review-1", "state": "gone", "started": True}}
    a = go(f, {"session": sess(), "review": gone}, NOW + 10)
    assert a["action"] == "fail" and a["then"] == "halt"
    assert "was started %d times without finishing" % limit in a["reason"]
    assert "the reviewer did not finish" in a["reason"]


def test_the_drivers_own_respawn_goes_through_the_cap():
    f = fly(on_fail="agent")
    spawn(f, "review-1", NOW)
    ss_of(f)["runs"] = F.run_limit(f["steps"][0])
    obs = {"session": sess(), "launch": {"title": "review-1", "failed": "boom"}}
    a = D._launch_verdict(f, obs, F._wait("second opinion in progress"), NOW + 5)
    assert a["action"] == "fail" and a["then"] == "halt"


def test_a_sub_step_is_not_a_start():
    f = fly(kind="command", command="x")
    ss_of(f)["runs"] = 99
    phase = {"action": "run", "phase": "send", "note": ""}
    assert F.bounded(f, dict(phase)) == phase


# --------------------------------------------------------------------------- #
# Why it ran again
# --------------------------------------------------------------------------- #
def test_each_repeat_of_a_review_says_why():
    f = fly(on_fail="agent", mode="security")
    spawn(f, "review-1", NOW)
    assert ss_of(f)["repeats"] == [] and ss_of(f)["starts"] == 1
    # Round 1: one finding → the agent → the stop runs again.
    text = "1. api.py:40 — the shell command is built from the request body"
    go(f, {"session": sess(), "review": report(text)}, NOW + 10)
    done = sess(worked_at=NOW + 20, turn_ended_at=NOW + 21)
    go(f, {"session": done}, NOW + 30)
    spawn(f, "review-2", NOW + 400)
    # Round 2's reviewer vanished → another is asked.
    gone = {"entry": {"title": "review-2", "state": "gone", "started": True}}
    a = F.next_action(f, {"session": sess(), "review": gone}, NOW + 500)
    assert a["action"] == "run"
    F.apply(f, dict(a, detail=dict(a["detail"], children=["review-3"])), NOW + 500)
    ss = ss_of(f)
    assert [(r["run"], r["why"]) for r in ss["repeats"]] == [
        (
            2,
            "after the agent's fix (round 1): the security review has 1 finding:",
        ),
        (3, "the reviewer did not finish — asking another reviewer"),
    ]
    assert ss["repeats"][0]["at"] == NOW + 400
    # It survives the store, and the pending reason is not left on the stop.
    assert _restart(f)["step_states"][f["steps"][0]["id"]]["repeats"] == ss["repeats"]
    assert F.AGAIN not in ss["detail"]


def test_a_first_start_records_no_repeat_and_old_records_load():
    f = fly(kind="command", command="x")
    go(f, {"session": sess()}, NOW)
    assert ss_of(f)["repeats"] == [] and ss_of(f)["runs"] == 1
    old = copy.deepcopy(f)
    for key in ("runs", "starts", "repeats"):
        old["step_states"][f["steps"][0]["id"]].pop(key)
    got = _restart(old)["step_states"][f["steps"][0]["id"]]
    assert (got["runs"], got["starts"], got["repeats"]) == (0, 0, [])


def test_the_repeats_log_is_bounded():
    ss = F._blank_step_state()
    for k in range(F.MAX_REPEATS + 5):
        ss["starts"] = k + 2
        F.note_repeat(ss, NOW + k, "why %d" % k)
    assert len(ss["repeats"]) == F.MAX_REPEATS
    assert ss["repeats"][-1]["why"] == "why %d" % (F.MAX_REPEATS + 4)


# --------------------------------------------------------------------------- #
# Through the driver's real pass and the stored record
# --------------------------------------------------------------------------- #
@pytest.fixture
def world(monkeypatch):
    """The driver's pass (``_step_member``: next_action → the intent mark →
    the effect → its outcome on the store) with only its edges faked."""
    import asyncio

    w = {"obs": {}, "titles": [], "delivered": [], "commands": 0}

    async def _observe(view, now):
        return dict(w["obs"])

    async def _spawn(flight, step, prompt, **kw):
        w["titles"].append("review-%d" % (len(w["titles"]) + 1))
        return w["titles"][-1]

    def _command(flight, step, folder):
        w["commands"] += 1

    monkeypatch.setattr(D, "observe", _observe)
    monkeypatch.setattr(D, "spawn_worker", _spawn)
    monkeypatch.setattr(D, "_start_command", _command)
    monkeypatch.setattr(D, "_session_obs", lambda f, now, agent: sess(folder="/w"))
    monkeypatch.setattr(D, "_deliver", lambda t, x: w["delivered"].append(x))
    monkeypatch.setattr(D, "_announce", lambda before, after: None)
    monkeypatch.setattr(D, "_repo_root", lambda title: "/repo")
    monkeypatch.setattr(D, "_close_abandoned_reviewers", lambda b, a: [])
    monkeypatch.setattr(D, "wake", lambda: None)
    monkeypatch.setattr(R, "_base_of", lambda flight: "main")
    monkeypatch.setattr(R, "_head_of", lambda flight, since="": ("sha1", bool(since)))

    def tick(fid, now, **obs):
        w["obs"] = dict({"session": sess()}, **obs)
        f = F.get(fid)
        out = asyncio.run(D._step_member(fid, f, f["cursor"], now))
        return out[1] if out else None

    w["tick"] = tick
    return w


def stored(fid):
    f = F.get(fid)
    return f, f["step_states"][f["steps"][0]["id"]]


def test_the_owners_route_a_clean_security_review_passes_in_one_round(world):
    """The route in the report: Security review (findings go to the agent),
    a reviewer that found nothing and said so in a sentence, as the worker
    footer asks ("a summary covering what changed, the tests you ran …")."""
    fid = fly(on_fail="agent", mode="security")["id"]
    tick = world["tick"]
    assert tick(fid, NOW)["action"] == "run"
    said = (
        "Security review of the diff against main: no exploitable "
        "vulnerabilities found. Reviewed 4 files; no tests were run. Open "
        "issues: none."
    )
    a = tick(fid, NOW + 60, review=report(said))
    assert a["action"] == "done"
    f, ss = stored(fid)
    assert ss["state"] == "done" and ss["rounds"] == 0 and ss["starts"] == 1
    assert f["cursor"] == 1
    assert world["titles"] == ["review-1"] and world["delivered"] == []


def test_an_unreadable_result_waits_for_the_person_through_the_real_ops(world):
    fid = fly(on_fail="agent", mode="security")["id"]
    tick = world["tick"]
    tick(fid, NOW)
    tick(fid, NOW + 60, review=report("My notes are in REVIEW.md."))
    f, ss = stored(fid)
    sid = f["steps"][0]["id"]
    assert f["state"] == "waiting_you" and ss["detail"]["ask"] == "unread"
    # Passes come and go: nothing is started, nothing is typed to the agent.
    for k in range(5):
        tick(fid, NOW + 100 + k)
    assert world["titles"] == ["review-1"] and world["delivered"] == []
    # "Run it again" is the step retry; it is not turned into anything else.
    D.operate(fid, "retry", sid)
    assert tick(fid, NOW + 200)["action"] == "run"
    assert world["titles"] == ["review-1", "review-2"]
    assert stored(fid)[1]["repeats"][0]["why"] == (
        "you ran it again — its result could not be read"
    )
    # "Count it as passed" is Done.
    tick(fid, NOW + 260, review=report("Still in REVIEW.md.", title="review-2"))
    D.operate(fid, "done", sid)
    f, ss = stored(fid)
    assert ss["state"] == "done" and f["cursor"] == 1
    assert ss["detail"]["receipt"] == "counted as passed by you"
    assert f["history"][-1]["note"].startswith("counted as passed by you")


def test_send_it_to_the_agent_through_the_real_op_types_the_findings(world):
    fid = fly(on_fail="agent", mode="security")["id"]
    tick = world["tick"]
    tick(fid, NOW)
    said = "The token is logged in plain text in auth.py; hash it first."
    tick(fid, NOW + 60, review=report(said))
    f, ss = stored(fid)
    sid = f["steps"][0]["id"]
    assert ss["detail"]["ask"] == "unread" and world["delivered"] == []
    D.fix(fid, sid)
    f, ss = stored(fid)
    assert f["state"] == "running" and ss["rounds"] == 1
    assert ss["detail"]["phase"] == "fix"
    assert len(world["delivered"]) == 1
    assert said in world["delivered"][0]
    assert "the reviewer reported:" in world["delivered"][0]
    assert world["titles"] == ["review-1"]  # no new reviewer until the fix is in


def test_the_cap_holds_through_the_real_pass_and_the_store(world):
    fid = fly(kind="command", command="make check")["id"]
    tick = world["tick"]
    limit = F.run_limit(F.get(fid)["steps"][0])
    for k in range(limit + 3):
        # Each pass finds the command's job record gone (a restart, another
        # server): before, it was started again every time, without end.
        tick(fid, NOW + k * 700, command=None)
    f, ss = stored(fid)
    assert world["commands"] == limit
    assert f["state"] == "halted" and ss["state"] == "failed"
    assert f["reason"].startswith(
        "Run a command was started %d times without finishing" % limit
    )
    started = [h["note"] for h in f["history"] if h["event"] == "started"]
    assert started[0] == "" and started[1] == (
        "run 2: running the command again (it was interrupted)"
    )
