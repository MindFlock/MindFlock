"""Flights driver (``backend.web.core.flight_driver``): the executors, the
pass, the announcements and the route operations — against fakes (a fake
server namespace, fake rows, a fake autopilot record), never the real engine
or ``~/.mindflock``."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from backend.web.core import events as _events
from backend.web.core import flight_driver as D
from backend.web.core import flights as F

NOW = time.time()


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    # A start reads (and may disarm) the session's fast-track record.
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "autopilot.json"))
    monkeypatch.setattr(D, "_JOBS", {})
    monkeypatch.setattr(D, "_REVIEWS", {})
    monkeypatch.setattr(D, "_CHECKS", {})
    yield


class FakeInst:
    def __init__(self, path="/repo"):
        self.Path = path
        self.Branch = "feat"
        self.Status = SimpleNamespace(name="Running")

    def GetWorktreePath(self):
        return self.Path

    def GetGitWorktree(self):
        return SimpleNamespace(GetRepoPath=lambda: self.Path)


@pytest.fixture
def srv(monkeypatch):
    ns = SimpleNamespace(
        _SERVER_BOOT_ID="boot-1",
        ENGINE=SimpleNamespace(instances={"s": FakeInst()}),
        _pending_rows=lambda: [],
        git_available=lambda: True,
        _peer_guard=SimpleNamespace(refusal=lambda inst, what: None),
        _lane_refusal=lambda title, lane: None,
        _publish_autopilot=lambda title: None,
        published=[],
    )
    monkeypatch.setattr(D, "_server", lambda: ns)
    return ns


@pytest.fixture
def emitted(monkeypatch):
    got = []
    unsub = _events.BUS.subscribe(
        lambda env: (
            got.append(env) if str(env.get("event", "")).startswith("flight.") else None
        )
    )
    yield got
    unsub()


@pytest.fixture
def row(monkeypatch):
    state = {"activity": "idle", "branch": "feat", "folder": "/repo", "pr_url": ""}

    def fake(flight, now, agent):
        out = {
            "present": flight["session"] == "s",
            "pending": False,
            "status": "running",
            "sleeping": False,
        }
        out.update(state)
        return out

    monkeypatch.setattr(D, "_session_obs", fake)
    return state


def fly(*steps, **kw):
    plan = F.save_plan({"name": "P", "steps": list(steps)})
    kw.setdefault("session", "s")
    return F.take_off(plan, **kw)


def run(coro):
    return asyncio.run(coro)


# --------------------------------------------------------------------------- #
# Executors
# --------------------------------------------------------------------------- #
def test_agent_step_delivers_the_filled_prompt_through_the_queue(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda title, text: sent.append((title, text)))
    f = fly(
        {"kind": "agent", "config": {"prompt": "Fix {subject} on {branch}"}},
        subject={"kind": "manual", "title": "login"},
        branch="feat",
    )
    run(D.step_flight(f["id"]))
    assert sent == [("s", "Fix login on feat")]
    got = F.get(f["id"])
    assert got["step_states"]["s1"]["state"] == "running"
    assert got["step_states"]["s1"]["detail"] == {"sent": True}
    assert got["repo_root"] == "/repo"


def test_deliver_uses_the_prompt_queue(srv, monkeypatch):
    calls = []
    monkeypatch.setattr(
        D._prompt_queue, "enqueue", lambda t, x: calls.append(("enq", t, x))
    )
    monkeypatch.setattr(
        D._prompt_queue, "set_flags", lambda t, **kw: calls.append(("flags", t, kw))
    )
    import backend.web.core.sleep as sleep_mod

    monkeypatch.setattr(
        sleep_mod, "ensure_awake", lambda inst, title, why, srv=None: (False, None)
    )
    D._deliver("s", "hello")
    assert calls == [
        ("enq", "s", "hello"),
        ("flags", "s", {"enabled": True, "held": False}),
    ]
    with pytest.raises(D._StepFailed):
        D._deliver("ghost", "x")


def test_ship_step_arms_the_lane_with_source_flight(srv, row, monkeypatch):
    from backend.web.core import lanes

    armed = []

    def fake_arm(title, lane, **kw):
        armed.append((title, lane, kw))
        return {"started": 123.0}

    monkeypatch.setattr(lanes, "arm_session", fake_arm)
    f = fly({"kind": "ship", "config": {"lane": "pr", "ask_first": True}})
    run(D.step_flight(f["id"]))
    ((title, lane, kw),) = armed
    assert (title, lane) == ("s", "pr")
    assert kw["source"] == "flight" and kw["item"] == f["id"]
    assert kw["ask_first"] is True and kw["require_workspace"] is False
    assert F.get(f["id"])["step_states"]["s1"]["detail"] == {"armed_at": 123.0}
    # Observed done on the next pass → step done → flight landed.
    monkeypatch.setattr(
        D._autopilot,
        "get",
        lambda t: {
            "state": "done",
            "lane": "pr",
            "depth": "pr",
            "source": "flight",
            "item": f["id"],
        },
    )
    run(D.step_flight(f["id"]))
    assert F.get(f["id"])["state"] == "done"


def test_ship_refusal_fails_the_step(srv, row, monkeypatch):
    from fastapi.responses import JSONResponse

    srv._lane_refusal = lambda title, lane: JSONResponse(
        {"error": "x works in this same folder"}, 409
    )
    f = fly({"kind": "ship", "config": {"lane": "push"}})
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert got["state"] == "halted" and got["reason"] == "x works in this same folder"


def test_wait_step_sets_its_timer(srv, row):
    f = fly({"kind": "wait", "config": {"minutes": 5}})
    run(D.step_flight(f["id"]))
    until = F.get(f["id"])["step_states"]["s1"]["detail"]["until"]
    assert 290 < until - time.time() <= 300


def test_notify_and_wait_chain_in_one_pass(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_run_notify", lambda f, s: sent.append(s["config"]["text"]))
    f = fly(
        {"kind": "notify", "config": {"text": "one"}},
        {"kind": "notify", "config": {"text": "two"}},
    )
    run(D.step_flight(f["id"]))
    assert sent == ["one", "two"]
    assert F.get(f["id"])["state"] == "done"


def test_command_step_runs_in_a_thread(srv, row, tmp_path):
    row["folder"] = str(tmp_path)
    f = fly(
        {"kind": "command", "config": {"command": "pwd; echo out"}},
        {"kind": "command", "config": {"command": "echo bad; exit 3"}},
    )
    run(D.step_flight(f["id"]))
    for _ in range(100):
        if not D._JOBS[(f["id"], "s1")]["running"]:
            break
        time.sleep(0.02)
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert got["step_states"]["s1"]["state"] == "done"
    assert str(tmp_path) in got["step_states"]["s1"]["detail"]["output"]
    for _ in range(100):
        job = D._JOBS.get((f["id"], "s2"))
        if job and not job["running"]:
            break
        time.sleep(0.02)
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert got["state"] == "halted" and got["reason"] == "exited 3: bad"
    assert (f["id"], "s1") not in D._JOBS


def test_ticket_step_calls_the_provider(srv, row, monkeypatch):
    calls = []

    class Prov:
        async def list_states(self):
            return [
                {"id": "500", "name": "Dev · Done", "label": "Done"},
                {"id": "400", "name": "In progress"},
            ]

        async def set_state(self, tid, state):
            calls.append(("state", tid, state))

        async def add_comment(self, tid, body):
            calls.append(("comment", tid, body))

    import backend.ticket_ingestion.config as cfg_mod
    import backend.ticket_ingestion.providers as prov_mod

    monkeypatch.setattr(
        cfg_mod,
        "config_for_launch",
        lambda _: SimpleNamespace(source_for=lambda k: object() if k == "sc" else None),
    )
    monkeypatch.setattr(prov_mod, "get_provider", lambda src: Prov())
    f = fly(
        {"kind": "ticket", "config": {"state": "Done", "comment": "Merged {ticket}"}},
        subject={"kind": "ticket", "source": "sc", "id": "42"},
    )
    run(D.step_flight(f["id"]))
    # "Done" is a label; set_state gets the provider's ID.
    assert calls == [("state", "42", "500"), ("comment", "42", "Merged 42")]
    assert F.get(f["id"])["state"] == "done"
    g = fly(
        {"kind": "ticket", "config": {"comment": "x"}},
        session="t",
        subject={"kind": "ticket", "source": "gone", "id": "1"},
    )
    srv.ENGINE.instances["t"] = FakeInst()
    run(D.step_flight(g["id"]))
    got = F.get(g["id"])
    assert got["state"] == "done" and got["step_states"]["s1"]["state"] == "skipped"


def test_verify_step_asks_for_the_checklist_then_runs_it(srv, row, monkeypatch):
    asked, ran = [], []

    def ensure(title):
        asked.append(title)
        return "s", ""

    srv._ensure_verify_plan = ensure

    async def fake_run(pid, req, payload):
        ran.append((pid, payload))
        return SimpleNamespace(status_code=202, body=b"{}")

    srv.run_test_plan = fake_run
    facts = {}
    monkeypatch.setattr(D, "_verify_obs", lambda f, ss, sess: dict(facts))
    f = fly({"kind": "verify", "config": {"who": "both"}})
    run(D.step_flight(f["id"]))
    assert asked == ["s"]  # the plan is found or made — nothing generated
    facts.update(
        plan="s",
        state="generated",
        steps=["s1"],
        settled=False,
        open_human=["look"],
        open_agent=["curl"],
        failed=[],
        live=False,
    )
    run(D.step_flight(f["id"]))
    # who "both": the agent walks only its own steps ("agent"); "Agent only"
    # would send walk "all" (tests/unit/test_verify_walker.py).
    assert ran == [("s", {"environment": "branch", "notes": "", "walk": "agent"})]
    assert F.get(f["id"])["step_states"]["s1"]["detail"]["run_started"] is True
    # The agent wrote its own steps and left one a person has to check: the
    # stop parks on them until they confirm.
    facts.update(
        open_agent=[],
        outcome="needs_you",
        latest_run_at=time.time() + 60,
        confirm_items=["look"],
    )
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert got["state"] == "waiting_you"
    assert got["step_states"]["s1"]["detail"]["items"] == ["look"]
    assert got["step_states"]["s1"]["detail"]["ask"] == "confirm"


def test_reviews_send_builds_the_consolidated_prompt(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda title, text: sent.append(text))
    from backend.ticket_ingestion.models import PRComment, PullRequest
    import datetime as dt

    pr = PullRequest(
        1, "feat", "abc", "main", "T", "https://pr/1", "", dt.datetime.now(), repo="o/r"
    )
    c = PRComment(
        id=9, kind="review", author="coderabbitai[bot]", body="rename x", url="u"
    )
    f = fly({"kind": "reviews", "config": {}})
    f = F.mutate(
        f["id"],
        lambda x: F.apply(
            x,
            {"action": "run", "detail": {"phase": "watch", "seeded": True, "seen": []}},
            NOW,
        ),
    )
    D._REVIEWS[f["id"]] = {
        "at": time.time(),
        "ids": ["9"],
        "comments": {"9": c},
        "pr": pr,
    }
    row["pr_url"] = "https://pr/1"
    run(D.step_flight(f["id"]))
    assert len(sent) == 1 and "rename x" in sent[0] and "PR #1" in sent[0]
    d = F.get(f["id"])["step_states"]["s1"]["detail"]
    assert d["phase"] == "agent" and d["seen"] == ["9"] and d["review_rounds"] == 1


def test_on_fail_agent_sends_the_failure_note(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda title, text: sent.append(text))
    monkeypatch.setattr(
        D, "_checks_obs", lambda *a: _async({"verdict": "failed", "failing": ["lint"]})
    )
    f = fly({"kind": "checks", "title": "CI", "config": {}, "on_fail": "agent"})
    run(D.step_flight(f["id"]))  # pending → run
    run(D.step_flight(f["id"]))  # failed → handed to the agent
    assert sent == [
        "[MindFlock route] CI failed: failing checks: lint\nFix it; the route retries the stop once you are done."
    ]
    got = F.get(f["id"])
    assert (
        got["step_states"]["s1"]["detail"]["phase"] == "fix"
        and got["step_states"]["s1"]["rounds"] == 1
    )


async def _async(value):
    return value


# --------------------------------------------------------------------------- #
# Announcing, lease, hooks
# --------------------------------------------------------------------------- #
def test_needs_you_is_announced_once_and_survives_a_restart(srv, row, emitted):
    f = fly(
        {"kind": "you", "config": {"text": "Approve"}}, {"kind": "notify", "config": {}}
    )
    run(D.step_flight(f["id"]))
    run(D.step_flight(f["id"]))
    names = [e["event"] for e in emitted]
    assert names.count("flight.needs_you") == 1
    ny = next(e for e in emitted if e["event"] == "flight.needs_you")
    assert (
        ny["session"] == "s"
        and ny["data"]["text"] == "Approve"
        and ny["data"]["items"] == []
    )
    assert ny["data"]["step"]["kind"] == "you"
    got = F.get(f["id"])
    # Keyed on when the stop started (a Retry starts it afresh and rings again).
    assert got["announced"] == ["s1:%d:you" % int(got["step_states"]["s1"]["since"])]
    D._announce(None, F.get(f["id"]))
    assert [e["event"] for e in emitted].count("flight.needs_you") == 1


def test_quiet_you_step_does_not_ring(srv, row, emitted):
    f = fly({"kind": "you", "config": {"text": "x", "notify": False}})
    run(D.step_flight(f["id"]))
    assert "flight.needs_you" not in [e["event"] for e in emitted]


def test_finished_is_announced_once(srv, row, emitted, monkeypatch):
    monkeypatch.setattr(D, "_run_notify", lambda f, s: None)
    f = fly({"kind": "notify", "config": {}})
    run(D.step_flight(f["id"]))
    run(D.step_flight(f["id"]))
    assert [e["event"] for e in emitted].count("flight.finished") == 1
    fin = next(e for e in emitted if e["event"] == "flight.finished")
    assert fin["data"]["state"] == "done" and fin["data"]["detail"] == "P finished"


def test_another_servers_lease_is_respected(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_run_notify", lambda f, s: sent.append(1))
    f = fly({"kind": "notify", "config": {}})
    F.claim(f["id"], "other-boot", time.time())
    run(D.step_flight(f["id"]))
    assert sent == [] and F.get(f["id"])["state"] == "running"


def test_session_removed_cancels_the_flight(srv, row, emitted):
    f = fly({"kind": "you", "config": {"text": "x"}})
    D.on_session_removed("s")
    got = F.get(f["id"])
    assert got["state"] == "cancelled" and got["reason"] == "its session was deleted"
    assert "flight.finished" in [e["event"] for e in emitted]
    D.on_session_removed("nobody")  # no flight: a no-op


def test_session_created_attaches_the_pending_flight(srv, emitted):
    srv.ENGINE.instances["sc-1"] = FakeInst("/main")
    f = F.arm_pending("sc-1", "builtin:ticket", {"kind": "ticket", "id": "1"})
    F.mutate(f["id"], lambda x: x.update(gone_since=5.0))
    got = D.on_session_created("sc-1")
    assert got["repo_root"] == "/main" and got["gone_since"] == 0.0
    assert emitted[-1]["event"] == "flight.changed"
    assert D.on_session_created("nobody") is None


def test_pass_prunes_and_announces_gone_flights(srv, emitted, monkeypatch):
    f = fly({"kind": "notify", "config": {}}, session="ghost")
    F.mutate(f["id"], lambda x: x.update(started=1.0, gone_since=1.0))
    run(D.run_pass())
    assert F.get(f["id"])["state"] == "cancelled"
    assert "flight.finished" in [e["event"] for e in emitted]


# --------------------------------------------------------------------------- #
# Operations
# --------------------------------------------------------------------------- #
def test_start_on_a_busy_session_keeps_its_agent_step(srv, row):
    from backend.web.core import prompt_queue as pq

    plan = F.save_plan({"name": "P", "steps": [{"kind": "agent"}, {"kind": "notify"}]})
    row["activity"] = "working"
    f = run(D.start({"plan_id": plan["id"], "title": "s"}))
    ss = f["step_states"]["s1"]
    assert f["cursor"] == 0 and ss["state"] == "running"
    # Working counts as started: a turn that ended just before take-off must
    # not wait hours for "the agent to start".
    assert ss["detail"]["worked_at"] > 0
    # Idle with nothing queued: the work so far is the agent step, as before.
    srv.ENGINE.instances["idle"] = FakeInst()
    row["activity"] = "idle"
    f = run(D.start({"plan_id": plan["id"], "title": "idle"}))
    assert f["cursor"] == 1
    # Idle but its task still waits (held) in its queue: a just-spawned worker.
    srv.ENGINE.instances["queued"] = FakeInst()
    pq.set_flags("queued", enabled=False, held=True)
    pq.enqueue("queued", "the task")
    f = run(D.start({"plan_id": plan["id"], "title": "queued"}))
    assert f["cursor"] == 0 and "worked_at" not in f["step_states"]["s1"]["detail"]
    # A LOOPING queue never empties, so a stop on it would never settle: a
    # looping session is never "in progress", idle or working.
    for activity in ("idle", "working"):
        name = "looping-" + activity
        srv.ENGINE.instances[name] = FakeInst()
        pq.enqueue(name, "check the build")
        pq.set_flags(name, enabled=True, loop=True)
        row["activity"] = activity
        f = run(D.start({"plan_id": plan["id"], "title": name}))
        assert f["cursor"] == 1


def test_start_attach_and_create(srv, monkeypatch):
    plan = F.save_plan(
        {
            "name": "P",
            "steps": [
                {"kind": "agent", "config": {"prompt": "do {subject}"}},
                {"kind": "notify"},
            ],
            "session": {"repo_path": "/r", "model": "opus"},
        }
    )
    f = run(D.start({"plan_id": plan["id"], "title": "s"}))
    # Attached to an idle session: an Agent stop with a prompt is sent.
    assert f["cursor"] == 0 and f["session"] == "s"
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": plan["id"], "title": "s"}))
    assert err.value.error == "in_flight"
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": plan["id"], "title": "ghost"}))
    assert err.value.status == 404
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": "nope"}))
    assert err.value.status == 404
    # No 501 any more: a subject of any kind is recorded on the flight.
    srv.ENGINE.instances["t1"] = FakeInst()
    tf = run(
        D.start(
            {
                "plan_id": plan["id"],
                "title": "t1",
                "subject": {
                    "kind": "ticket",
                    "source": "sc",
                    "id": "1",
                    "title": "Fix",
                },
            }
        )
    )
    assert tf["subject"]["kind"] == "ticket" and tf["subject"]["id"] == "1"

    created, names = [], []
    import backend.web.core.session_create as sc

    async def fake_create(payload, **kw):
        created.append(payload)
        return 202, {"title": "new-%d" % (len(names) + 1)}

    monkeypatch.setattr(sc, "create_result", fake_create)
    g = run(
        D.start(
            {"plan_id": plan["id"], "subject": {"kind": "schedule", "title": "nightly"}}
        )
    )
    assert created == [
        {
            "repo_path": "/r",
            "prompt": "do nightly",
            "profile_model": "opus",
            # Named for the saved route, not its task (judge 8 finding 3).
            "name_from": "P",
            # session.started's from: a start by a person (by "user").
            "from": "new",
        }
    ]
    assert g["session"] == "new-1" and g["step_states"]["s1"]["state"] == "running"
    assert g["step_states"]["s1"]["detail"] == {"seeded": True}
    # A task of its own names the session, and so does a ticket: five tasks on
    # one route must not all be called after the route.
    for more in (
        {"prompt": "Fix the login timeout"},
        {"subject": {"kind": "ticket", "source": "jira", "id": "7", "title": "T"}},
        {"subject": {"kind": "pr", "id": "9", "title": "Bump deps"}},
    ):
        created.clear()
        names.append(1)
        run(D.start({"plan_id": plan["id"], **more}))
        assert "name_from" not in created[0], more

    async def refuse(payload, **kw):
        return 409, {"error": "title taken"}

    monkeypatch.setattr(sc, "create_result", refuse)
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": plan["id"], "repo_path": "/x"}))
    assert (err.value.status, err.value.error) == (409, "title taken")
    bare = F.save_plan({"name": "B", "steps": [{"kind": "notify"}]})
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": bare["id"]}))
    assert err.value.error == "no_repo"


def test_operate_done_on_verify_is_refused_no_blanket_done(srv, monkeypatch):
    """docs/behaviors.md §5: a Verify stop waiting on you moves on when its
    behaviors are answered, or on Skip — Done no longer passes them unseen."""
    from backend.web.core import test_plans as tp

    recorded = []
    monkeypatch.setattr(
        tp,
        "record_result",
        lambda pid, sid, res, note="", by="": recorded.append((pid, sid, res, by)),
    )
    f = fly({"kind": "verify", "config": {"who": "you"}})
    F.mutate(
        f["id"],
        lambda x: F.apply(
            x, {"action": "you", "detail": {"plan": "s", "items": ["a"]}}, NOW
        ),
    )
    with pytest.raises(F.FlightError) as err:
        D.operate(f["id"], "done", "s1", "")
    assert (err.value.status, err.value.error) == (409, "answer_behaviors")
    assert "Skip" in err.value.detail
    assert recorded == []
    assert F.get(f["id"])["state"] == "waiting_you"
    # Skip still moves it on.
    assert D.operate(f["id"], "skip", "s1")["state"] == "done"


def test_jumping_back_over_a_running_review_closes_its_reviewer(srv, monkeypatch):
    """The route started at Review by mistake and was moved back to the agent
    stop: the reviewer it had spawned ran on with nothing to read its verdict,
    and the agent stop counted it as one of its own workers."""
    from backend.web.core.flight_kinds import review as rv

    closed = []
    monkeypatch.setattr(
        rv, "_close", lambda parent, t: closed.append((parent, t)) or "deleted"
    )
    srv._created_epoch = lambda inst: getattr(inst, "created", 0.0)
    for name, parent in (
        ("review-1", "s"),
        ("review-2", "s"),
        ("review-3", "s"),
        ("review-4", "someone-else"),
    ):
        inst = FakeInst()
        inst.Parent, inst.created = parent, NOW
        srv.ENGINE.instances[name] = inst
    f = fly(
        {"kind": "agent", "config": {"prompt": "go"}},
        {"kind": "review"},
        {"kind": "review", "config": {"keep": True}},
        start_at="s2",
    )

    def reviewing(x, sid, who):
        ss = x["step_states"][sid]
        ss.update(state="running", since=NOW)
        ss["detail"] = {"children": [who], "base": "abc"}

    F.mutate(f["id"], lambda x: reviewing(x, "s2", "review-1"))
    D.operate(f["id"], "jump", "s1")
    D.wait_reviewer_closes()  # the close runs behind the op's answer
    assert closed == [("s", "review-1")]
    # Ops that leave it its reviewer close nothing; keep=true is never closed.
    F.mutate(f["id"], lambda x: reviewing(x, "s3", "review-2"))
    D.operate(f["id"], "pause")
    D.operate(f["id"], "resume")
    D.operate(f["id"], "jump", "s1")
    D.wait_reviewer_closes()
    assert closed == [("s", "review-1")]
    # Cancelling the route leaves the stop "running" with its reviewer, but
    # nothing will read the verdict any more: it is closed too.
    # A title that now names another session's reviewer is never closed.
    F.mutate(f["id"], lambda x: reviewing(x, "s2", "review-4"))
    D.operate(f["id"], "jump", "s1")
    D.wait_reviewer_closes()
    assert closed == [("s", "review-1")]
    F.mutate(f["id"], lambda x: reviewing(x, "s2", "review-3"))
    D.operate(f["id"], "cancel")
    D.wait_reviewer_closes()
    assert closed[-1] == ("s", "review-3")


def test_stopping_a_route_answers_before_its_reviewer_has_closed(srv, monkeypatch):
    """Stop the route waited on the reviewer session closing (git reads, the
    session's end). The op answers first; the close follows on its own."""
    import threading

    from backend.web.core.flight_kinds import review as rv

    gate, closed = threading.Event(), []

    def slow_close(parent, t):
        gate.wait(10)
        closed.append((parent, t))
        return "deleted"

    monkeypatch.setattr(rv, "_close", slow_close)
    srv._created_epoch = lambda inst: getattr(inst, "created", 0.0)
    inst = FakeInst()
    inst.Parent, inst.created = "s", NOW
    srv.ENGINE.instances["review-1"] = inst
    f = fly(
        {"kind": "agent", "config": {"prompt": "go"}}, {"kind": "review"}, start_at="s2"
    )

    def reviewing(x):
        ss = x["step_states"]["s2"]
        ss.update(state="running", since=NOW)
        ss["detail"] = {"children": ["review-1"], "base": "abc"}

    F.mutate(f["id"], reviewing)
    try:
        after = D.operate(f["id"], "cancel")  # returns while the close is held
        assert after["state"] == "cancelled" and closed == []
    finally:
        gate.set()
    D.wait_reviewer_closes()
    assert closed == [("s", "review-1")]


def test_operate_done_on_a_verify_failure_handed_to_you_still_works(srv):
    f = fly({"kind": "verify", "config": {"who": "both"}, "on_fail": "you"})
    F.mutate(
        f["id"],
        lambda x: F.apply(
            x, {"action": "fail", "reason": "Failed · 1: a", "then": "you"}, NOW
        ),
    )
    assert D.operate(f["id"], "done", "s1", "")["state"] == "done"


def test_let_the_agent_fix_it_on_a_halted_verify_stop(srv, row, monkeypatch):
    """The halted Verify stop's "Let the agent fix it": the failure goes to the
    agent, the stop waits in the fix phase, one fix round is counted."""
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda t, x: sent.append((t, x)))
    f = fly({"kind": "verify", "title": "Verify", "config": {"who": "both"}})
    F.mutate(
        f["id"],
        lambda x: F.apply(x, {"action": "fail", "reason": "Failed · 2: a; b"}, NOW),
    )
    assert F.get(f["id"])["state"] == "halted"
    got = D.step_op(f["id"], "s1", "fix", {})["flight"]
    ss = got["step_states"]["s1"]
    assert got["state"] == "running" and ss["detail"]["phase"] == "fix"
    assert ss["rounds"] == 1 and ss["detail"]["reason"] == "Failed · 2: a; b"
    assert sent and sent[0][1].startswith("[MindFlock route] Verify failed: Failed · 2")
    # Not failed any more: a second press is refused.
    with pytest.raises(F.FlightError) as err:
        D.step_op(f["id"], "s1", "fix", {})
    assert err.value.error == "not_failed"


def test_let_the_agent_fix_it_halts_again_when_the_agent_cannot_be_asked(
    srv, row, monkeypatch
):
    def gone(t, x):
        raise D._StepFailed("the session is gone")

    monkeypatch.setattr(D, "_deliver", gone)
    f = fly({"kind": "verify", "title": "Verify", "config": {}})
    F.mutate(
        f["id"],
        lambda x: F.apply(x, {"action": "fail", "reason": "Failed · 1: a"}, NOW),
    )
    got = D.step_op(f["id"], "s1", "fix", {})["flight"]
    assert got["state"] == "halted"
    assert "the session is gone" in got["reason"]
    assert got["step_states"]["s1"]["state"] == "failed"


def test_operate_errors_and_remove(srv):
    with pytest.raises(F.FlightError) as err:
        D.operate("f_nope", "pause")
    assert err.value.status == 404
    f = fly({"kind": "you", "config": {}})
    with pytest.raises(F.FlightError) as err:
        D.remove(f["id"])
    assert err.value.error == "in_flight"
    D.operate(f["id"], "cancel")
    D.remove(f["id"])
    assert F.get(f["id"]) is None


def test_list_dto_keeps_twenty_finished(srv):
    for i in range(23):
        f = fly({"kind": "notify", "config": {}}, session="l%d" % i)
        F.mutate(f["id"], lambda x, i=i: F.op_cancel(x, now=NOW + i))
    live = fly({"kind": "notify", "config": {}}, session="live")
    out = D.list_dto()
    assert out[0]["id"] == live["id"] and len(out) == 21
    assert len(D.list_dto(True)) == 24


# --------------------------------------------------------------------------- #
# Review fixes
# --------------------------------------------------------------------------- #
def test_pause_during_an_effect_neither_repeats_nor_unpauses(srv, row, monkeypatch):
    """Review #1: a pause landing between the intent and the outcome keeps
    the effect's outcome, stays paused, and the prompt is sent ONCE."""
    sent = []

    def deliver(title, text):
        sent.append(text)
        # A person presses Pause while the prompt is being delivered.
        D.operate(f["id"], "pause")

    monkeypatch.setattr(D, "_deliver", deliver)
    f = fly({"kind": "agent", "config": {"prompt": "go"}})
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert sent == ["go"] and got["state"] == "paused"
    ss = got["step_states"]["s1"]
    assert ss["state"] == "running" and ss["detail"] == {"sent": True}
    D.operate(f["id"], "resume")
    run(D.step_flight(f["id"]))
    run(D.step_flight(f["id"]))
    assert sent == ["go"]


def test_cancel_during_an_effect_drops_the_outcome(srv, row, monkeypatch):
    """Review #1: the flight was cancelled mid-effect — nothing is applied on
    top of it and nothing runs again."""
    from backend.web.core import lanes

    armed = []

    def fake_arm(title, lane, **kw):
        armed.append(lane)
        D.operate(f["id"], "cancel")
        return {"started": 1.0}

    monkeypatch.setattr(lanes, "arm_session", fake_arm)
    f = fly({"kind": "ship", "config": {"lane": "push"}})
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert armed == ["push"] and got["state"] == "cancelled"
    assert "performing" not in got["step_states"]["s1"]["detail"]
    run(D.step_flight(f["id"]))
    assert armed == ["push"]


def test_a_flight_moved_before_the_intent_is_not_performed(srv, row, monkeypatch):
    """Review #1: the intent is only recorded if the flight is as it was read."""
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda t, x: sent.append(x))
    f = fly({"kind": "agent", "config": {"prompt": "go"}})
    real = D.observe

    async def observe_then_skip(flight, now):
        out = await real(flight, now)
        D.operate(f["id"], "skip", "s1")
        return out

    monkeypatch.setattr(D, "observe", observe_then_skip)
    run(D.step_flight(f["id"]))
    assert sent == [] and F.get(f["id"])["state"] == "done"


def test_an_unchanged_wait_writes_nothing(srv, row, monkeypatch):
    """Review #6: an hour-long agent step must not rewrite flights.json (nor
    announce) every pass once its wait has stopped changing."""
    monkeypatch.setattr(D, "_deliver", lambda t, x: None)
    f = fly({"kind": "agent", "config": {"prompt": "go"}})
    run(D.step_flight(f["id"]))
    row["activity"] = "working"
    run(D.step_flight(f["id"]))  # records worked_at
    saves = []
    real = F._save_flights_locked
    monkeypatch.setattr(
        F, "_save_flights_locked", lambda fl: saves.append(1) or real(fl)
    )
    run(D.step_flight(f["id"]))
    run(D.step_flight(f["id"]))
    # Nothing: the step's wait does not, and the lease (claim) is refreshed
    # only every flight_driver._LEASE_REFRESH_S.
    assert len(saves) == 0


def test_ticket_state_must_exist(srv, row, monkeypatch):
    """Review #2: an unknown state fails clearly, naming the real ones."""

    class Prov:
        async def list_states(self):
            return [{"id": "1", "name": "Started"}, {"id": "2", "name": "Shipped"}]

        async def set_state(self, tid, state):
            raise AssertionError("never called")

        async def add_comment(self, tid, body):
            raise AssertionError("never called")

    import backend.ticket_ingestion.config as cfg_mod
    import backend.ticket_ingestion.providers as prov_mod

    monkeypatch.setattr(
        cfg_mod,
        "config_for_launch",
        lambda _: SimpleNamespace(source_for=lambda k: object()),
    )
    monkeypatch.setattr(prov_mod, "get_provider", lambda src: Prov())
    f = fly(
        {"kind": "ticket", "config": {"state": "Done"}},
        subject={"kind": "ticket", "source": "sc", "id": "9"},
    )
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert got["state"] == "halted"
    assert got["reason"] == "the tracker has no state 'Done' (it has: Started, Shipped)"
    assert "performing" not in got["step_states"]["s1"]["detail"]


def test_ticket_with_no_state_only_comments(srv, row, monkeypatch):
    calls = []

    class Prov:
        async def list_states(self):
            raise AssertionError("not needed")

        async def set_state(self, tid, state):
            calls.append("state")

        async def add_comment(self, tid, body):
            calls.append(body)

    import backend.ticket_ingestion.config as cfg_mod
    import backend.ticket_ingestion.providers as prov_mod

    monkeypatch.setattr(
        cfg_mod,
        "config_for_launch",
        lambda _: SimpleNamespace(
            source_for=lambda k: SimpleNamespace(start_state="x")
        ),
    )
    monkeypatch.setattr(prov_mod, "get_provider", lambda src: Prov())
    f = fly(
        *[s for s in F.get_plan("builtin:ticket")["steps"] if s["kind"] == "ticket"],
        subject={"kind": "ticket", "source": "sc", "id": "9"},
    )
    run(D.step_flight(f["id"]))
    assert calls == ["Merged by MindFlock"] and F.get(f["id"])["state"] == "done"


def test_start_with_a_bad_step_creates_no_session(srv, monkeypatch):
    """Review #3."""
    import backend.web.core.session_create as sc

    created = []

    async def fake_create(payload, **kw):
        created.append(payload)
        return 202, {"title": "orphan"}

    monkeypatch.setattr(sc, "create_result", fake_create)
    plan = F.save_plan(
        {"name": "P", "steps": [{"kind": "notify"}], "session": {"repo_path": "/r"}}
    )
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": plan["id"], "start_at": "nope"}))
    assert err.value.error == "unknown_step" and created == []


def test_start_announces_the_halted_flight_it_replaces(srv, emitted):
    """Review #4."""
    plan = F.save_plan({"name": "P", "steps": [{"kind": "notify"}]})
    old = run(D.start({"plan_id": plan["id"], "title": "s", "start_at": "s1"}))
    F.mutate(
        old["id"],
        lambda f: F.apply(f, {"action": "fail", "reason": "x", "then": "halt"}, NOW),
    )
    emitted.clear()
    run(D.start({"plan_id": plan["id"], "title": "s", "start_at": "s1"}))
    fin = [e for e in emitted if e["event"] == "flight.finished"]
    assert [e["data"]["id"] for e in fin] == [old["id"]]
    assert fin[0]["data"]["reason"] == "replaced by a new route"
    assert any(k.startswith("finished:") for k in F.get(old["id"])["announced"])


def test_the_pass_sweeps_a_finish_nobody_announced(srv, emitted):
    """Review #4: intake's arm_pending replaces without announcing; the pass
    says it once."""
    f = F.arm_pending("s", "builtin:schedule", {"kind": "schedule"})
    F.mutate(
        f["id"],
        lambda x: F.apply(x, {"action": "fail", "reason": "x", "then": "halt"}, NOW),
    )
    F.arm_pending("s", "builtin:schedule", {"kind": "schedule"})
    emitted.clear()
    run(D.run_pass())
    run(D.run_pass())
    fin = [
        e
        for e in emitted
        if e["event"] == "flight.finished" and e["data"]["id"] == f["id"]
    ]
    assert len(fin) == 1


def test_an_effect_that_fails_with_on_fail_agent_tells_the_agent(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_deliver", lambda t, x: sent.append(x))
    monkeypatch.setattr(
        D,
        "_ensure_checklist",
        lambda f: (_ for _ in ()).throw(D._StepFailed("no checklist")),
    )
    f = fly({"kind": "verify", "title": "Verify", "config": {}, "on_fail": "agent"})
    run(D.step_flight(f["id"]))
    assert sent and sent[0].startswith("[MindFlock route] Verify failed: no checklist")
    assert F.get(f["id"])["step_states"]["s1"]["detail"]["phase"] == "fix"


# --------------------------------------------------------------------------- #
# Live flights: ad-hoc starts, absorbing a fast-track, steps changed in the air
# --------------------------------------------------------------------------- #
def _own_run(title="s", **kw):
    rec = D._autopilot.arm(
        title, kw.pop("depth", "pr"), source="session", lane="pr", message="Fix it"
    )
    if kw:
        rec = D._autopilot.update(title, **kw)
    return rec


def test_absorbed_ship_steps_drive_lanes_like_normal_ones(srv, row, monkeypatch):
    from backend.web.core import lanes

    srv._session_stage = lambda inst: {"stage": "committed"}
    published = []
    srv._publish_autopilot = published.append
    _own_run()
    plan = F.save_plan({"name": "P", "steps": [{"kind": "agent"}, {"kind": "notify"}]})
    absorbed = []
    f = run(D.start({"plan_id": plan["id"], "title": "s"}, absorbed))
    assert absorbed == ["push", "pr"]
    assert [(s["id"], s["kind"]) for s in f["steps"]] == [
        ("s1", "agent"),
        ("s3", "ship"),
        ("s4", "ship"),
        ("s2", "notify"),
    ]
    assert f["cursor"] == 1 and f["steps"][1]["config"]["message"] == "Fix it"
    assert f["history"][-1]["event"] == "added"
    # The run is disarmed: the flight carries the ladder on, alone.
    assert D._autopilot.get("s") is None and published == ["s"]
    armed = []

    def fake_arm(title, lane, **kw):
        armed.append((title, lane, kw["source"], kw["item"]))
        return {"started": 1.0}

    monkeypatch.setattr(lanes, "arm_session", fake_arm)
    run(D.step_flight(f["id"]))
    assert armed == [("s", "push", "flight", f["id"])]
    rec = {"state": "done", "lane": "push", "depth": "push"}
    rec.update(source="flight", item=f["id"])
    monkeypatch.setattr(D._autopilot, "get", lambda t: dict(rec))
    run(D.step_flight(f["id"]))
    assert armed[-1] == ("s", "pr", "flight", f["id"])
    assert F.get(f["id"])["cursor"] == 2


def test_a_halted_run_is_absorbed_with_its_reason(srv):
    srv._session_stage = lambda inst: {"stage": "agent"}
    _own_run(state="halted", reason="pre-commit failed")
    f = run(D.start({"title": "s", "steps": [{"kind": "notify"}]}))
    assert f["plan_id"] == "adhoc" and f["plan_name"] == "Route on s"
    assert [(s["id"], s["kind"], s["config"].get("lane")) for s in f["steps"]] == [
        ("s2", "ship", "commit"),
        ("s3", "ship", "push"),
        ("s4", "ship", "pr"),
        ("s1", "notify", None),
    ]
    assert f["cursor"] == 0
    assert f["step_states"][f["steps"][0]["id"]]["state"] == "pending"
    assert "pre-commit failed" in f["history"][-1]["note"]
    assert D._autopilot.get("s") is None


def test_runs_that_are_not_absorbed_are_left_alone(srv):
    srv._session_stage = lambda inst: {"stage": ""}
    plan = F.save_plan({"name": "P", "steps": [{"kind": "notify"}]})
    for kw in ({"state": "done"}, {}):
        _own_run(**kw)
        body = {"plan_id": plan["id"], "title": "s"}
        if not kw:
            body["absorb_fasttrack"] = False
        absorbed = []
        f = run(D.start(body, absorbed))
        assert absorbed == [] and [s["kind"] for s in f["steps"]] == ["notify"]
        assert D._autopilot.get("s") is not None
        F.mutate(f["id"], lambda x: F.op_cancel(x))
    # A flight's own record is never taken for the session's run.
    D._autopilot.arm("s", "push", source="flight", item="f_old")
    f = run(D.start({"plan_id": plan["id"], "title": "s"}))
    assert len(f["steps"]) == 1 and D._autopilot.get("s")["item"] == "f_old"


def test_adhoc_start_needs_a_session_or_a_folder(srv, monkeypatch):
    with pytest.raises(F.FlightError) as err:
        run(D.start({"steps": [{"kind": "notify"}]}))
    assert (err.value.status, err.value.error) == (400, "needs_title")
    with pytest.raises(F.PlanError):
        run(D.start({"title": "s", "steps": [{"kind": "moon"}]}))
    with pytest.raises(F.FlightError) as err:
        run(D.start({"plan_id": "p_nope", "title": "s", "steps": []}))
    assert err.value.error == "unknown_plan"
    import backend.web.core.session_create as sc

    created = []

    async def fake_create(payload, **kw):
        created.append(payload)
        return 202, {"title": "new-1"}

    monkeypatch.setattr(sc, "create_result", fake_create)
    f = run(
        D.start(
            {
                "steps": [{"kind": "agent", "config": {"prompt": "go"}}],
                "repo_path": "/r",
            }
        )
    )
    assert created == [{"repo_path": "/r", "prompt": "go", "from": "new"}]
    assert (f["session"], f["plan_name"], f["plan_id"]) == (
        "new-1",
        "Route on new-1",
        "adhoc",
    )
    assert f["step_states"]["s1"]["detail"] == {"seeded": True}
    # A subject's headline names the flight; plan + steps = both, in order.
    plan = F.save_plan({"name": "P", "steps": [{"kind": "agent"}, {"kind": "notify"}]})
    srv.ENGINE.instances["t"] = FakeInst()
    g = run(
        D.start(
            {
                "plan_id": plan["id"],
                "title": "t",
                "steps": [{"kind": "wait", "config": {"minutes": 1}}],
                "subject": {"kind": "manual", "title": "Login bug"},
            }
        )
    )
    assert g["plan_id"] == plan["id"] and g["plan_name"] == "P"
    assert [s["kind"] for s in g["steps"]] == ["agent", "notify", "wait"]
    srv.ENGINE.instances["u"] = FakeInst()
    h = run(
        D.start(
            {
                "title": "u",
                "steps": [{"kind": "notify"}],
                "subject": {"kind": "manual", "title": "Login bug"},
            }
        )
    )
    assert h["plan_name"] == "Login bug"


def test_change_steps_announces_and_wakes(srv, row, emitted, monkeypatch):
    woke = []
    monkeypatch.setattr(D, "wake", lambda: woke.append(1))
    f = fly({"kind": "agent"}, {"kind": "notify"})
    after = D.change_steps(
        f["id"], "add", raw={"kind": "wait", "config": {"minutes": 2}}
    )
    assert [s["id"] for s in after["steps"]] == ["s1", "s2", "s3"]
    after = D.change_steps(f["id"], "edit", "s3", {"title": "Breathe"})
    assert after["steps"][2]["title"] == "Breathe"
    after = D.change_steps(f["id"], "remove", "s2")
    assert [s["id"] for s in after["steps"]] == ["s1", "s3"]
    assert [e["event"] for e in emitted] == ["flight.changed"] * 3
    assert len(woke) == 3
    with pytest.raises(F.FlightError) as err:
        D.change_steps("f_nope", "add", raw={"kind": "notify"})
    assert err.value.status == 404
    # The flying stop goes too: the flight sits paused right before s3.
    after = D.change_steps(f["id"], "remove", "s1")
    assert (after["state"], after["reason"], after["cursor"]) == (
        "paused",
        "stop removed",
        0,
    )
    assert [s["id"] for s in after["steps"]] == ["s3"]


def test_a_step_added_to_a_finishing_flight_is_flown(srv, row, monkeypatch):
    sent = []
    monkeypatch.setattr(D, "_run_notify", lambda flight, step: sent.append(step["id"]))
    f = fly({"kind": "notify"})
    D.change_steps(f["id"], "add", raw={"kind": "notify"})
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert sent == ["s1", "s2"] and got["state"] == "done"


def test_a_halt_point_stops_the_pass_before_its_executor(
    srv, row, emitted, monkeypatch
):
    sent = []
    monkeypatch.setattr(D, "_run_notify", lambda flight, step: sent.append(step["id"]))
    f = fly({"kind": "notify"}, {"kind": "notify", "halt": True}, {"kind": "notify"})
    run(D.step_flight(f["id"]))
    got = F.get(f["id"])
    assert sent == ["s1"]  # s2's executor never ran
    assert (got["cursor"], got["state"], got["reason"]) == (1, "paused", "halt point")
    assert got["step_states"]["s2"]["detail"]["halt_hit"] is True
    assert got["history"][-1]["event"] == "halted_at"
    assert emitted[-1]["event"] == "flight.changed"
    assert emitted[-1]["new"] == "paused"
    run(D.step_flight(f["id"]))  # a paused flight is not driven
    assert sent == ["s1"]
    D.operate(f["id"], "resume")
    run(D.step_flight(f["id"]))
    assert sent == ["s1", "s2", "s3"] and F.get(f["id"])["state"] == "done"


def test_change_steps_sets_and_clears_a_halt_point(srv, row, emitted):
    f = fly({"kind": "agent"}, {"kind": "notify"})
    after = D.change_steps(f["id"], "edit", "s2", {"halt": True})
    assert after["steps"][1]["halt"] is True
    after = D.change_steps(f["id"], "edit", "s1", {"halt": True})  # the current one
    assert after["steps"][0]["halt"] is True
    after = D.change_steps(f["id"], "edit", "s1", {"halt": False})
    assert "halt" not in after["steps"][0]
    assert [e["event"] for e in emitted] == ["flight.changed"] * 3


# --------------------------------------------------------------------------- #
# Removing the stop that is flying (round 11): its side effects stop
# --------------------------------------------------------------------------- #
def test_removing_a_flying_ship_step_disarms_its_lane(srv, row, emitted, monkeypatch):
    disarmed = []
    recs = {}
    monkeypatch.setattr(D._autopilot, "get", lambda t: recs.get(t))
    monkeypatch.setattr(D._autopilot, "disarm", lambda t: disarmed.append(t) or True)
    f = fly({"kind": "ship", "config": {"lane": "push"}}, {"kind": "notify"})
    recs["s"] = {
        "source": "flight",
        "item": f["id"],
        "lane": "push",
        "state": "running",
    }
    after = D.change_steps(f["id"], "remove", "s1")
    assert disarmed == ["s"]
    assert (after["state"], after["reason"]) == ("paused", "stop removed")
    assert emitted[-1]["event"] == "flight.changed"
    # Your own fast-track run (or another flight's) is never touched.
    g = fly(
        {"kind": "ship", "config": {"lane": "push"}}, {"kind": "notify"}, session="t"
    )
    recs["t"] = {"source": "session", "lane": "push", "state": "running"}
    D.change_steps(g["id"], "remove", "s1")
    assert disarmed == ["s"]


def test_removing_a_step_ahead_disarms_nothing_and_forgets_its_job(
    srv, row, monkeypatch
):
    disarmed = []
    monkeypatch.setattr(
        D._autopilot,
        "get",
        lambda t: {"source": "flight", "item": "x", "state": "running"},
    )
    monkeypatch.setattr(D._autopilot, "disarm", lambda t: disarmed.append(t))
    f = fly(
        {"kind": "notify"},
        {"kind": "ship"},
        {"kind": "command", "config": {"command": "true"}},
    )
    D._JOBS[(f["id"], "s3")] = {"running": True}
    after = D.change_steps(f["id"], "remove", "s3")
    assert after["state"] == "running" and disarmed == []
    assert (f["id"], "s3") not in D._JOBS


def test_a_lane_armed_for_a_step_removed_meanwhile_is_disarmed(srv, row, monkeypatch):
    from backend.web.core import lanes

    f = fly({"kind": "ship", "config": {"lane": "push"}}, {"kind": "notify"})
    disarmed = []
    monkeypatch.setattr(
        D._autopilot,
        "get",
        lambda t: {"source": "flight", "item": f["id"], "state": "running"},
    )
    monkeypatch.setattr(D._autopilot, "disarm", lambda t: disarmed.append(t))

    def arm_while_removed(title, lane, **kw):
        # The route lands between the intent and the outcome.
        F.mutate(f["id"], lambda x: F.op_remove_step(x, "s1"))
        return {"started": 1.0}

    monkeypatch.setattr(lanes, "arm_session", arm_while_removed)
    run(D.step_flight(f["id"]))
    assert disarmed == ["s"]
    got = F.get(f["id"])
    assert (got["state"], [s["id"] for s in got["steps"]]) == ("paused", ["s2"])


def test_resume_after_removing_the_last_flying_stop_lands(srv, row, emitted):
    f = fly({"kind": "notify"}, {"kind": "you"})
    D.operate(f["id"], "skip", "s1")
    D.change_steps(f["id"], "remove", "s2")
    got = F.get(f["id"])
    assert (got["state"], got["cursor"], len(got["steps"])) == ("paused", 1, 1)
    run(D.run_pass())  # a paused flight is not driven
    assert F.get(f["id"])["state"] == "paused"
    after = D.operate(f["id"], "resume")
    assert after["state"] == "done"
    assert emitted[-1]["event"] == "flight.finished"


# --------------------------------------------------------------------------- #
# A quiet pass costs nothing: no store read, no copy of every flight, no write
# --------------------------------------------------------------------------- #
def _count(monkeypatch, name):
    calls = []
    real = getattr(F, name)
    monkeypatch.setattr(F, name, lambda *a, **kw: calls.append(1) or real(*a, **kw))
    return calls


def test_a_pass_over_waiting_flights_never_reads_or_writes_the_store(
    srv, row, monkeypatch
):
    """Flights parked on the person are stepped every pass, for days. Once a
    pass has nothing new to record it must not re-read flights.json, take its
    lock file or rewrite it: twenty waiting flights used to be twenty full
    reads and copies of the store every five seconds."""
    for n in range(6):
        srv.ENGINE.instances["w%d" % n] = FakeInst()
        fly({"kind": "you"}, {"kind": "notify"}, session="w%d" % n)
    run(D.run_pass())
    run(D.run_pass())
    assert {f["state"] for f in F.list_flights(False)} == {"waiting_you"}
    reads = _count(monkeypatch, "_read_bytes")
    saves = _count(monkeypatch, "_save_flights_locked")
    loads = _count(monkeypatch, "_load_flights_locked")
    for _ in range(3):
        run(D.run_pass())
    assert (reads, saves, loads) == ([], [], [])


def test_a_pass_with_no_flights_never_takes_the_store_lock(srv, monkeypatch):
    loads = _count(monkeypatch, "_load_flights_locked")
    run(D.run_pass())
    assert loads == []


def test_due_leases_are_refreshed_in_one_write(srv, row, monkeypatch):
    ids = []
    for n in range(5):
        srv.ENGINE.instances["w%d" % n] = FakeInst()
        ids.append(fly({"kind": "you"}, session="w%d" % n)["id"])
    run(D.run_pass())
    t0 = time.time()
    assert all(F.get(i)["owner"] == "boot-1" for i in ids)
    saves = _count(monkeypatch, "_save_flights_locked")
    later = t0 + D._LEASE_REFRESH_S + 1
    monkeypatch.setattr(D.time, "time", lambda: later)
    run(D.run_pass())
    assert len(saves) == 1
    assert all(F.get(i)["owner_at"] == later for i in ids)


def test_refresh_leases_never_takes_over_anothers_lease():
    f = fly({"kind": "you"})
    F.claim(f["id"], "other-boot", 100.0)
    assert F.refresh_leases([f["id"], "f_nope"], "boot-1", 200.0) == 0
    got = F.get(f["id"])
    assert (got["owner"], got["owner_at"]) == ("other-boot", 100.0)
    assert F.refresh_leases([f["id"]], "other-boot", 300.0) == 1
    assert F.get(f["id"])["owner_at"] == 300.0


def test_prune_still_stamps_and_cancels_a_gone_sessions_flight(monkeypatch):
    f = fly({"kind": "you"}, session="gone")
    loads = _count(monkeypatch, "_load_flights_locked")
    t = f["started"] + F.ARM_GRACE_S + 1
    assert F.prune({"other"}, t) == []
    assert F.get(f["id"])["gone_since"] == t  # the stamp was written
    n = len(loads)
    assert F.prune({"other"}, t + 1) == []  # inside the grace: nothing to write
    assert len(loads) == n
    out = F.prune({"other"}, t + F.GONE_GRACE_S + 1)
    assert [x["id"] for x in out] == [f["id"]]
    assert F.get(f["id"])["state"] == "cancelled"


def test_prune_clears_the_stamp_when_the_session_is_back():
    f = fly({"kind": "you"}, session="back")
    t = f["started"] + F.ARM_GRACE_S + 1
    F.prune(set(), t)
    assert F.get(f["id"])["gone_since"] == t
    F.prune({"back"}, t + 1)
    assert F.get(f["id"])["gone_since"] == 0.0


def test_list_where_copies_only_what_is_kept():
    a = fly({"kind": "you"}, session="a")
    b = fly({"kind": "you"}, session="b")
    F.mutate(b["id"], lambda x: F._finish(x, "cancelled", "test", time.time()))
    got = F.list_where(lambda f: f["state"] not in F.FINAL)
    assert [f["id"] for f in got] == [a["id"]]
    got[0]["state"] = "scribbled"
    assert F.get(a["id"])["state"] != "scribbled"
