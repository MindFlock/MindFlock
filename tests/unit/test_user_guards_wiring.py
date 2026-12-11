"""The guard hooks (core.user_guards) at every prompt and launch site that
the first change left out: the queue drain, the queue's Send now, every
relaunch (``agent_sessions._ensure_agent_session``), the ticket pipeline's
own ticket and PR-review creates, and the server's ticket start.

Hooks are real scripts (python under tmp_path). tmux is never touched: the
drain's send, the tmux recorder from test_agent_sessions and the engine's
NewInstance are stubbed and record what would have happened.
"""

from __future__ import annotations

import json
import sys
import textwrap
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import agent_sessions, prompt_queue, queue_driver
from backend.web.core import proc
from backend.web.core import user_guards as ug
from tests.unit.test_agent_sessions import (
    FakeInst,
    FakeProc,
    FakeProvider,
    Recorder,
    _wire_agent,
)

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    path = tmp_path / "guards" / "user_guards.json"
    path.parent.mkdir()
    monkeypatch.setenv("MINDFLOCK_USER_GUARDS_FILE", str(path))
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "pq.json"))
    ug._reset_for_tests()
    yield path
    ug._reset_for_tests()


def _script(tmp_path, body: str, name: str = "hook.py") -> str:
    p = tmp_path / name
    p.write_text("import json, sys\n" + textwrap.dedent(body))
    return "%s %s" % (sys.executable, p)


def _configure(*hooks):
    clean, err = ug.validate(list(hooks))
    assert not err, err
    ug.save(clean)


def _deny(tmp_path, event, reason="not today", count=None):
    tail = "open(%r, 'a').write('x')\n" % str(count) if count else ""
    _configure(
        {
            "event": event,
            "name": "policy",
            "command": _script(
                tmp_path, tail + "print(%r, file=sys.stderr)\nsys.exit(2)\n" % reason
            ),
        }
    )


def _rewrite(tmp_path, to="REWRITTEN"):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(tmp_path, "print(json.dumps({'prompt': %r}))\n" % to),
        }
    )


# --------------------------------------------------------------------------- #
# the queue drain
# --------------------------------------------------------------------------- #
class _QInst:
    Title = "alpha"
    Program = "claude"

    def GetWorktreePath(self):  # noqa: N802
        return "/tmp/alpha"


@pytest.fixture
def drain(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {"alpha": _QInst()})
    monkeypatch.setattr(queue_driver, "_dialog_on_screen", lambda i, n: False)
    sent = []
    monkeypatch.setattr(
        server, "_send_to_agent", lambda n, t, submit=True: sent.append(t) or True
    )
    prompt_queue.enqueue("alpha", "ship the thing")
    prompt_queue.set_flags("alpha", enabled=True)
    return SimpleNamespace(sent=sent, item=prompt_queue.peek_next("alpha"))


def test_drain_deny_types_nothing_pauses_the_queue_and_keeps_the_item(tmp_path, drain):
    _deny(tmp_path, "prompt.send", "no shipping on Friday")
    rec = {"idle_since": 5.0}
    ok = queue_driver._send_queued_item("alpha", "mf_alpha", drain.item, rec, 1.0)
    assert ok is False and drain.sent == []
    state = prompt_queue.get_state("alpha")
    assert state["enabled"] is False
    assert [i["text"] for i in state["items"]] == ["ship the thing"]
    assert rec["idle_since"] is None
    assert ug.recent()[0]["reason"] == "no shipping on Friday"


def test_drain_rewrite_types_the_new_text_and_keeps_the_original(tmp_path, drain):
    _rewrite(tmp_path)
    rec: dict = {}
    assert queue_driver._send_queued_item(
        "alpha", "mf_alpha", drain.item, rec, time.time()
    )
    assert drain.sent == ["REWRITTEN"]
    assert rec["sent_text"] == "REWRITTEN"


def test_drain_with_no_hooks_is_unchanged(drain):
    assert queue_driver._send_queued_item(
        "alpha", "mf_alpha", drain.item, {}, time.time()
    )
    assert drain.sent == ["ship the thing"]


# --------------------------------------------------------------------------- #
# Send now
# --------------------------------------------------------------------------- #
@pytest.fixture
def send_now(monkeypatch, drain):
    monkeypatch.setattr(server, "_driven_elsewhere", lambda req, t, p: None)
    monkeypatch.setattr(server, "_agent_session_ready", lambda i, t: ("mf_alpha", None))
    monkeypatch.setattr(server, "_note_human_input", lambda t: None)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    monkeypatch.setattr(server, "_held_down", lambda t: False, raising=False)
    return drain


def _post_send_now(item_id):
    return client.post("/api/instances/alpha/queue/send_now", json={"id": item_id})


def test_send_now_deny_is_403_and_the_item_stays(tmp_path, send_now):
    _deny(tmp_path, "prompt.send", "held for review")
    r = _post_send_now(send_now.item["id"])
    assert r.status_code == 403, r.text
    assert "held for review" in r.json()["error"]
    assert r.json()["reason"] == "guard_denied"
    assert send_now.sent == []
    assert [i["text"] for i in prompt_queue.list_queue("alpha")] == ["ship the thing"]


def test_send_now_rewrite_is_typed_and_said(tmp_path, send_now):
    _rewrite(tmp_path, "safe")
    r = _post_send_now(send_now.item["id"])
    assert r.status_code == 200, r.text
    assert send_now.sent == ["safe"]
    g = r.json()["guard"]
    assert (
        g["rewritten"]
        and g["original"] == "ship the thing"
        and g["sent_text"] == "safe"
    )


# --------------------------------------------------------------------------- #
# every relaunch: agent_sessions._ensure_agent_session
# --------------------------------------------------------------------------- #
@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(proc, "run_capped", r)
    return r


def _inst():
    i = FakeInst()
    i.Title = "Title"
    return i


def test_relaunch_deny_launches_nothing_and_says_why(tmp_path, rec, monkeypatch):
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    _wire_agent(monkeypatch, FakeProvider())
    _deny(tmp_path, "agent.launch", "agents are off this week")
    name, err = agent_sessions._ensure_agent_session(_inst(), "Title")
    assert name == "mindflock_Title"
    assert err == (
        "Agent launch refused by your guard hook “policy”: agents are off this week"
    )
    assert rec.argvs("new-session") == []


def test_relaunch_allowed_launches_as_before(tmp_path, rec, monkeypatch):
    rec.responses = {"has-session": FakeProc(1), "new-session": FakeProc(0)}
    _wire_agent(monkeypatch, FakeProvider())
    _configure({"event": "agent.launch", "command": _script(tmp_path, "sys.exit(0)\n")})
    name, err = agent_sessions._ensure_agent_session(_inst(), "Title")
    assert err is None and len(rec.argvs("new-session")) == 1


def test_a_live_agent_is_attached_without_running_the_hook(tmp_path, rec, monkeypatch):
    count = tmp_path / "runs"
    rec.responses = {"has-session": FakeProc(0)}
    _wire_agent(monkeypatch, FakeProvider())
    _deny(tmp_path, "agent.launch", count=count)
    assert agent_sessions._ensure_agent_session(_inst(), "Title")[1] is None
    assert not count.exists()


def test_a_relaunch_deny_is_remembered_until_the_hooks_change(
    tmp_path, rec, monkeypatch
):
    count = tmp_path / "runs"
    rec.responses = {"has-session": FakeProc(1)}
    _wire_agent(monkeypatch, FakeProvider())
    _deny(tmp_path, "agent.launch", count=count)
    for _ in range(3):  # the drain retrying a dead agent every pass
        assert agent_sessions._ensure_agent_session(_inst(), "Title")[1]
    assert count.read_text() == "x"  # the script ran once
    _deny(tmp_path, "agent.launch", "still no", count=count)  # a save forgets it
    assert "still no" in agent_sessions._ensure_agent_session(_inst(), "Title")[1]
    assert count.read_text() == "xx"


def test_the_deny_memo_expires(tmp_path, monkeypatch):
    count = tmp_path / "runs"
    _deny(tmp_path, "agent.launch", count=count)
    inst = SimpleNamespace(Title="t", Program="claude")
    assert not ug.check_launch(inst).allowed
    real = time.monotonic
    monkeypatch.setattr(ug.time, "monotonic", lambda: real() + ug.DENY_MEMO_SECONDS + 1)
    assert not ug.check_launch(inst).allowed
    assert count.read_text() == "xx"


# --------------------------------------------------------------------------- #
# the ticket pipeline (its own process; same hooks file)
# --------------------------------------------------------------------------- #
def _runner():
    from backend.ticket_ingestion.session_runner import SessionRunner

    r = SessionRunner.__new__(SessionRunner)
    r._mode = "worktree"
    r._persist = lambda inst: None
    r.config = None
    return r


@pytest.fixture
def engine(monkeypatch):
    from backend import session as cs_session
    from backend.ticket_ingestion import session_runner as sr

    made = []

    class _Made:
        def Start(self, first):  # noqa: N802
            made.append("started")

    monkeypatch.setattr(
        cs_session, "NewInstance", lambda opts: made.append(opts.title) or _Made()
    )
    monkeypatch.setattr(sr, "_resolve_program", lambda agent: "claude")
    monkeypatch.setattr(sr, "_decorate_red_zones", lambda p, prog, dirs: p)
    monkeypatch.setattr(sr, "_launch_workdirs", lambda url: [])
    return made


def test_pipeline_ticket_deny_raises_before_anything_is_made(tmp_path, engine):
    from backend.ticket_ingestion.session_runner import GuardDenied

    seen = tmp_path / "doc.json"
    _configure(
        {
            "event": "session.create",
            "name": "policy",
            "command": _script(
                tmp_path,
                "d = json.load(sys.stdin)\nopen(%r, 'w').write(json.dumps(d))\n"
                "print(json.dumps({'decision': 'deny', 'reason': 'repo frozen'}))\n"
                % str(seen),
            ),
        }
    )
    with pytest.raises(GuardDenied, match="repo frozen"):
        _runner()._create_instance("sc-1", "feature/sc-1/x", "do it", "git@x:y/z.git")
    assert engine == []
    doc = json.loads(seen.read_text())
    assert doc["source"] == "ticket" and doc["title"] == "sc-1"
    assert doc["repo"] == "git@x:y/z.git" and "do it" in doc["prompt"]


def test_pipeline_pr_review_launch_deny(tmp_path, engine, monkeypatch):
    from backend.ticket_ingestion import config as ti_config
    from backend.ticket_ingestion.session_runner import GuardDenied

    monkeypatch.setattr(ti_config, "agent_now", lambda f, d: "claude")
    _deny(tmp_path, "agent.launch", "no reviews by agents")
    with pytest.raises(GuardDenied, match="Agent launch refused"):
        _runner()._create_pr_instance("pr-7", "feat", str(tmp_path), "review", "o/r")
    assert engine == []


def test_pipeline_with_no_hooks_starts_as_before(engine):
    _runner()._create_instance("sc-2", "feature/sc-2/x", "do it")
    assert engine == ["sc-2", "started"]


def test_check_start_collects_warnings_and_names_the_event(tmp_path):
    _configure(
        {
            "event": "session.create",
            "command": _script(tmp_path, "sys.exit(1)\n", "a.py"),
        },
        {
            "event": "agent.launch",
            "name": "gate",
            "command": _script(tmp_path, "sys.exit(2)\n", "b.py"),
        },
    )
    v = ug.check_start(title="t", repo="r", agent="claude")
    assert not v.allowed and v.event == "agent.launch" and len(v.warnings) == 1
    assert v.message().startswith("Agent launch refused by your guard hook “gate”")


# --------------------------------------------------------------------------- #
# the server's own ticket start (core/ticket_start.py)
# --------------------------------------------------------------------------- #
def test_ticket_start_asks_the_guards_before_the_session_exists():
    import inspect

    from backend.web.core import ticket_start

    src = inspect.getsource(ticket_start.launch)
    guard = src.index("_user_guards.check_start(")
    assert guard < src.index("srv.session.NewInstance(")
    assert guard < src.index("srv.ENGINE.instances[title] = inst")
    assert "raise RuntimeError(guard.message())" in src


# --------------------------------------------------------------------------- #
# server.py's other launch paths: resume, copy, intake reopen, Cursor adopt
# --------------------------------------------------------------------------- #
class _Paused:
    Title = "p1"
    Program = "claude"
    PeerShare = ""
    ProfileId = ""
    ProfileModel = ""

    def __init__(self, wt):
        self._wt = wt
        self.resumed = 0

    def GetWorktreePath(self):  # noqa: N802
        return self._wt

    def Resume(self):  # noqa: N802
        self.resumed += 1


@pytest.fixture
def person_start(monkeypatch):
    async def no_refusal(body):
        return None

    monkeypatch.setattr(server, "_person_memory_refusal", no_refusal)
    monkeypatch.setattr(server._launch_gate, "note_start", lambda t: None)


def test_resume_deny_is_403_and_nothing_resumes(tmp_path, monkeypatch, person_start):
    inst = _Paused(str(tmp_path))
    monkeypatch.setattr(server.ENGINE, "instances", {"p1": inst})
    monkeypatch.setattr(server, "_session_overlay_env", lambda i: {})
    monkeypatch.setattr(server._ports, "env_for", lambda t: {})
    _deny(tmp_path, "agent.launch", "paused for the audit")
    r = client.post("/api/instances/p1/resume", json={})
    assert r.status_code == 403, r.text
    assert "paused for the audit" in r.json()["error"]
    assert inst.resumed == 0


def test_copy_deny_is_403_and_no_copy_is_registered(
    tmp_path, monkeypatch, person_start
):
    src = _Paused(str(tmp_path))
    instances = {"p1": src}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    monkeypatch.setattr(server, "_session_branches", lambda: {})
    seen = tmp_path / "doc.json"
    _configure(
        {
            "event": "session.create",
            "command": _script(
                tmp_path,
                "open(%r, 'w').write(sys.stdin.read())\nsys.exit(2)\n" % str(seen),
            ),
        }
    )
    r = client.post("/api/instances/p1/copy", json={})
    assert r.status_code == 403, r.text
    assert list(instances) == ["p1"]
    doc = json.loads(seen.read_text())
    assert doc["source"] == "copy" and doc["repo"] == str(tmp_path)


def test_intake_reopen_and_cursor_adopt_ask_before_starting():
    import inspect

    src = inspect.getsource(server.intake_reopen)
    assert src.index("_user_guards.refuse_create(") < src.index("session.NewInstance(")
    src = inspect.getsource(server._create_inplace_session)
    guard = src.index("_user_guards.check_start(")
    assert guard < src.index("inst.Start, True")
    # a denied folder stays marked seen: not re-adopted every tick
    denied = src[guard : src.index("inst.Start, True")]
    assert "_CURSOR_SEEN" not in denied and "return" in denied


# --------------------------------------------------------------------------- #
# MindFlock's own queued notes pass; the last runs persist and are shared
# --------------------------------------------------------------------------- #
def test_the_drain_types_mindflock_notes_past_a_deny_hook(tmp_path, drain):
    from backend.web.core import send_outcome, team_runs

    _deny(tmp_path, "prompt.send", count=tmp_path / "runs")
    notes = [
        send_outcome.CONTINUE_AFTER_RESTART,
        "[MindFlock PR watch] #7: every check passed.",
        team_runs.NUDGE_TEXT,
    ]
    for text in notes:
        prompt_queue.clear("alpha")
        prompt_queue.enqueue("alpha", text)
        item = prompt_queue.peek_next("alpha")
        assert queue_driver._send_queued_item("alpha", "mf_alpha", item, {}, 1.0)
    assert drain.sent == notes
    assert not (tmp_path / "runs").exists()  # the hook never ran
    assert prompt_queue.get_state("alpha")["enabled"] is True


def _forget_memory():
    with ug._LOCK:
        ug._STATUS.clear()
        del ug._RECENT[:]
        ug._RUNS_KEY["key"] = None


def test_the_last_runs_survive_a_restart(tmp_path):
    import os

    _deny(tmp_path, "agent.launch", "not today")
    ug.check("agent.launch", {"title": "t"})
    hid = ug.load()[0]["id"]
    _forget_memory()  # a restart: only the file is left
    assert ug.status()[hid]["effect"] == "denied"
    assert ug.recent()[0]["reason"] == "not today"
    assert os.stat(ug.runs_path()).st_mode & 0o777 == 0o600


def test_a_denial_in_another_process_shows_in_recent(tmp_path):
    import os
    import subprocess

    _deny(tmp_path, "session.create", "pipeline says no")
    ug.recent()  # this process has read the file once
    code = (
        "from backend.web.core import user_guards as u;"
        "assert not u.check('session.create', {'title': 'sc-9'}).allowed"
    )
    subprocess.run([sys.executable, "-c", code], check=True, env=dict(os.environ))
    latest = ug.recent()[0]
    assert latest["title"] == "sc-9" and latest["reason"] == "pipeline says no"
