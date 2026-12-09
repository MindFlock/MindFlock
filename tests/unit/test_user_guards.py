"""Guard hooks the person configures (core.user_guards, routes/user_guards.py).

Each hook here is a real script run through the shell (a small Python file
under tmp_path), so the stdin document, exit codes, stdout JSON, timeouts and
fail-open/closed are exercised for real. The send and create routes are
driven with their tmux / git seams stubbed: nothing is typed or created.
"""

from __future__ import annotations

import json
import os
import sys
import textwrap
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import prompt_queue
from backend.web.core import user_guards as ug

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
    p.write_text("import json, sys, os, time\n" + textwrap.dedent(body))
    return "%s %s" % (sys.executable, p)


def _configure(*hooks):
    clean, err = ug.validate(list(hooks))
    assert not err, err
    ug.save(clean)
    return clean


# --------------------------------------------------------------------------- #
# no hooks: nothing runs
# --------------------------------------------------------------------------- #
def test_no_hooks_runs_nothing(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a process was started with no hooks configured")

    monkeypatch.setattr(ug.subprocess, "Popen", boom)
    for event in ug.EVENTS:
        v = ug.check(event, {"title": "t"})
        assert v.allowed and not v.rewritten and not v.warnings and v.ran == 0
    assert ug.queued_prompt("t", None, {"id": "1"}, "hi") == "hi"
    assert ug.check_launch(SimpleNamespace(Title="t", Program="claude")) is ug.ALLOW


def test_hooks_for_another_event_do_not_run(tmp_path):
    _configure({"event": "agent.launch", "command": _script(tmp_path, "sys.exit(2)\n")})
    v = ug.check("prompt.send", {"prompt": "x"})
    assert v.allowed and v.ran == 0


# --------------------------------------------------------------------------- #
# the protocol
# --------------------------------------------------------------------------- #
def test_stdin_document_and_exit_zero_allows(tmp_path):
    seen = tmp_path / "seen.json"
    cmd = _script(
        tmp_path,
        """
        doc = json.load(sys.stdin)
        doc["env_event"] = os.environ.get("MINDFLOCK_GUARD_EVENT")
        open(%r, "w").write(json.dumps(doc))
        """ % str(seen),
    )
    _configure({"event": "prompt.send", "command": cmd})
    v = ug.check(
        "prompt.send",
        ug.document(
            "prompt.send",
            title="w",
            repo="/r",
            agent="claude",
            source="send",
            prompt="hello",
        ),
    )
    assert v.allowed and not v.rewritten and v.ran == 1
    doc = json.loads(seen.read_text())
    assert doc == {
        "event": "prompt.send",
        "title": "w",
        "repo": "/r",
        "agent": "claude",
        "source": "send",
        "prompt": "hello",
        "env_event": "prompt.send",
    }


def test_exit_two_denies_with_the_last_stderr_line(tmp_path):
    cmd = _script(
        tmp_path,
        'print("noise", file=sys.stderr)\nprint("no deploys on Friday", file=sys.stderr)\nsys.exit(2)\n',
    )
    _configure({"event": "session.create", "command": cmd, "name": "friday"})
    v = ug.check("session.create", {"title": "x"})
    assert not v.allowed
    assert v.reason == "no deploys on Friday"
    assert v.hook == "friday"
    assert "friday" in v.message("Session") and "no deploys on Friday" in v.message(
        "Session"
    )
    last = ug.status()[ug.load()[0]["id"]]
    assert last["effect"] == "denied" and last["code"] == 2
    assert ug.recent()[0]["effect"] == "denied"


def test_json_deny_wins_whatever_the_exit_code(tmp_path):
    cmd = _script(
        tmp_path, 'print(json.dumps({"decision": "deny", "reason": "too long"}))\n'
    )
    _configure({"event": "prompt.send", "command": cmd})
    v = ug.check("prompt.send", {"prompt": "x" * 10})
    assert not v.allowed and v.reason == "too long"


def test_rewrite_chains_and_keeps_order(tmp_path):
    a = _script(
        tmp_path,
        'd = json.load(sys.stdin)\nprint(json.dumps({"prompt": d["prompt"] + " A"}))\n',
        "a.py",
    )
    b = _script(
        tmp_path,
        'd = json.load(sys.stdin)\nprint(json.dumps({"decision": "allow", "prompt": d["prompt"] + " B"}))\n',
        "b.py",
    )
    _configure(
        {"event": "prompt.send", "command": a}, {"event": "prompt.send", "command": b}
    )
    v = ug.check("prompt.send", {"prompt": "go"})
    assert v.allowed and v.rewritten and v.prompt == "go A B" and v.ran == 2
    body = v.sent_body("go", v.prompt)
    assert (
        body["rewritten"] is True
        and body["original"] == "go"
        and body["sent_text"] == "go A B"
    )


def test_a_rewrite_is_ignored_outside_prompt_send(tmp_path):
    cmd = _script(tmp_path, 'print(json.dumps({"prompt": "other"}))\n')
    _configure({"event": "session.create", "command": cmd})
    v = ug.check("session.create", {"prompt": "task"})
    assert v.allowed and not v.rewritten and v.prompt is None


def test_first_deny_stops_later_hooks(tmp_path):
    marker = tmp_path / "second-ran"
    first = _script(tmp_path, "sys.exit(2)\n", "a.py")
    second = _script(tmp_path, "open(%r, 'w').write('x')\n" % str(marker), "b.py")
    _configure(
        {"event": "agent.launch", "command": first},
        {"event": "agent.launch", "command": second},
    )
    assert not ug.check("agent.launch", {}).allowed
    assert not marker.exists()


@pytest.mark.parametrize(
    "body,why",
    [
        ("sys.exit(1)\n", "exited 1"),
        ('print("not json")\n', "not a JSON object"),
        ('print(json.dumps({"decision": "maybe"}))\n', "unknown decision"),
        ('print(json.dumps({"prompt": 3}))\n', "prompt must be a string"),
    ],
)
def test_failures_fail_open_by_default_with_a_warning(tmp_path, body, why):
    _configure(
        {"event": "prompt.send", "command": _script(tmp_path, body), "name": "broken"}
    )
    v = ug.check("prompt.send", {"prompt": "p"})
    assert v.allowed and not v.rewritten
    assert len(v.warnings) == 1 and "broken" in v.warnings[0] and why in v.warnings[0]
    assert ug.status()[ug.load()[0]["id"]]["effect"] == "failed-open"
    assert ug.recent()[0]["effect"] == "failed-open"


def test_fail_closed_denies_on_failure(tmp_path):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(tmp_path, "sys.exit(3)\n"),
            "fail": "closed",
        }
    )
    v = ug.check("prompt.send", {"prompt": "p"})
    assert not v.allowed and "fail closed" in v.reason and "exited 3" in v.reason


def test_timeout_is_a_failure_and_kills_the_script(tmp_path):
    cmd = _script(tmp_path, "time.sleep(30)\n")
    _configure(
        {"event": "prompt.send", "command": cmd, "timeout": 0.5, "fail": "closed"}
    )
    t0 = time.monotonic()
    v = ug.check("prompt.send", {"prompt": "p"})
    assert time.monotonic() - t0 < 10
    assert not v.allowed and "timed out after 0.5s" in v.reason


def test_a_command_that_does_not_exist_fails_open(tmp_path):
    _configure({"event": "session.create", "command": str(tmp_path / "missing-script")})
    v = ug.check("session.create", {})
    assert v.allowed and v.warnings and "exited 127" in v.warnings[0]


def test_disabled_hooks_do_not_run(tmp_path):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(tmp_path, "sys.exit(2)\n"),
            "enabled": False,
        }
    )
    assert ug.check("prompt.send", {"prompt": "p"}).allowed


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "hook,err",
    [
        ({"event": "nope", "command": "x"}, "event must be one of"),
        ({"event": "prompt.send", "command": "  "}, "command is empty"),
        (
            {"event": "prompt.send", "command": "x", "timeout": 0.1},
            "timeout must be between",
        ),
        (
            {"event": "prompt.send", "command": "x", "timeout": "soon"},
            "timeout must be a number",
        ),
        ({"event": "prompt.send", "command": "x", "fail": "maybe"}, "fail must be"),
        ("x", "each hook is an object"),
    ],
)
def test_validate_refuses_bad_hooks(hook, err):
    hooks, why = ug.validate([hook])
    assert hooks == [] and err in why


def test_validate_fills_defaults_and_unique_ids():
    hooks, err = ug.validate(
        [
            {"event": "prompt.send", "command": "a", "id": "same"},
            {"event": "agent.launch", "command": "b", "id": "same"},
        ]
    )
    assert not err
    assert (
        hooks[0]["timeout"] == ug.DEFAULT_TIMEOUT
        and hooks[0]["fail"] == "open"
        and hooks[0]["enabled"]
    )
    assert hooks[0]["id"] == "same" and hooks[1]["id"] != "same"


def test_store_is_owner_only_and_an_unreadable_file_means_no_hooks(store):
    _configure({"event": "prompt.send", "command": "true"})
    assert oct(os.stat(store).st_mode & 0o777) == "0o600"
    store.write_text("{broken")
    assert ug.load() == []


# --------------------------------------------------------------------------- #
# the queue driver's helper
# --------------------------------------------------------------------------- #
def test_queued_prompt_denied_pauses_the_queue_and_keeps_the_item(tmp_path):
    prompt_queue.enqueue("w", "ship it")
    prompt_queue.set_flags("w", enabled=True)
    item = prompt_queue.peek_next("w")
    _configure(
        {
            "event": "prompt.send",
            "command": _script(
                tmp_path, 'print("held", file=sys.stderr)\nsys.exit(2)\n'
            ),
        }
    )
    assert ug.queued_prompt("w", None, item, item["text"]) is None
    state = prompt_queue.get_state("w")
    assert state["enabled"] is False
    assert [i["text"] for i in state["items"]] == ["ship it"]
    assert ug.recent()[0]["reason"] == "held"


def test_queued_prompt_rewrite_returns_the_new_text(tmp_path):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(tmp_path, 'print(json.dumps({"prompt": "REDACTED"}))\n'),
        }
    )
    assert ug.queued_prompt("w", None, {"id": "1"}, "secret=abc") == "REDACTED"


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
def test_routes_list_save_and_test(tmp_path):
    cmd = _script(
        tmp_path,
        'd = json.load(sys.stdin)\nprint(json.dumps({"prompt": d["prompt"].upper()}))\n',
    )
    r = client.put(
        "/api/user-guards",
        json={"hooks": [{"event": "prompt.send", "command": cmd, "name": "shout"}]},
    )
    assert r.status_code == 200, r.text
    hid = r.json()["hooks"][0]["id"]
    assert r.json()["events"] == list(ug.EVENTS)
    t = client.post("/api/user-guards/test", json={"id": hid})
    assert t.status_code == 200, t.text
    out = t.json()
    assert out["effect"] == "rewritten" and out["prompt"] == ug.SAMPLE_PROMPT.upper()
    assert out["sent"]["test"] is True
    listed = client.get("/api/user-guards").json()
    assert listed["hooks"][0]["last"]["effect"] == "rewritten"
    assert listed["recent"] == []  # a test run is not a denial to report


def test_route_test_an_unsaved_hook_and_bad_input(tmp_path):
    t = client.post(
        "/api/user-guards/test",
        json={
            "hook": {
                "event": "agent.launch",
                "command": _script(tmp_path, "sys.exit(2)\n"),
            }
        },
    )
    assert t.json()["effect"] == "denied"
    assert client.post("/api/user-guards/test", json={"id": "nope"}).status_code == 404
    assert (
        client.put(
            "/api/user-guards", json={"hooks": [{"event": "x", "command": "y"}]}
        ).status_code
        == 400
    )


def test_routes_are_owner_only(monkeypatch):
    from backend.web.core import auth

    async def no(scope):
        return False

    monkeypatch.setattr(auth, "may_configure", no)
    assert client.get("/api/user-guards").status_code == 403
    assert client.put("/api/user-guards", json={"hooks": []}).status_code == 403
    assert client.post("/api/user-guards/test", json={"id": "x"}).status_code == 403


def test_no_mcp_tool_names_the_guard_routes():
    import backend.mcp.tools as tools

    src = open(tools.__file__, encoding="utf-8").read()
    assert "user-guards" not in src and "user_guards" not in src


# --------------------------------------------------------------------------- #
# the send route
# --------------------------------------------------------------------------- #
class _Inst:
    Title = "w"
    Program = "claude"

    def GetWorktreePath(self):  # noqa: N802
        return "/tmp/w"


@pytest.fixture
def sent(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {"w": _Inst()})
    monkeypatch.setattr(server, "_driven_elsewhere", lambda req, title, payload: None)
    monkeypatch.setattr(server, "_budget_locked", lambda t: False)
    monkeypatch.setattr(server, "_flock_typed", lambda inst, title, once: False)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda title: False)
    monkeypatch.setattr(server, "_held_down", lambda title: False)
    monkeypatch.setattr(server._flight_driver, "on_prompt", lambda title: None)
    out = SimpleNamespace(texts=[])

    def deliver(inst, title, text, **kw):
        out.texts.append(text)
        return True, ""

    monkeypatch.setattr(server, "_deliver_to_agent", deliver)
    return out


def test_send_denied_is_403_with_the_reason_and_nothing_typed(tmp_path, sent):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(
                tmp_path,
                'print(json.dumps({"decision": "deny", "reason": "no prod"}))\n',
            ),
            "name": "prod",
        }
    )
    r = client.post("/api/instances/w/send", json={"text": "deploy prod"})
    assert r.status_code == 403
    body = r.json()
    assert (
        body["reason"] == "guard_denied"
        and "no prod" in body["error"]
        and body["guard"]["hook"] == "prod"
    )
    assert sent.texts == []


def test_send_rewritten_types_the_new_text_and_says_so(tmp_path, sent):
    _configure(
        {
            "event": "prompt.send",
            "command": _script(
                tmp_path, 'print(json.dumps({"prompt": "safe text"}))\n'
            ),
        }
    )
    r = client.post("/api/instances/w/send", json={"text": "raw text"})
    assert r.status_code == 200, r.text
    assert sent.texts == ["safe text"]
    g = r.json()["guard"]
    assert (
        g["rewritten"] and g["original"] == "raw text" and g["sent_text"] == "safe text"
    )


def test_send_with_no_hooks_is_unchanged(sent):
    r = client.post("/api/instances/w/send", json={"text": "hello"})
    assert r.status_code == 200 and "guard" not in r.json()
    assert sent.texts == ["hello"]


def test_unsubmitted_typing_is_not_hooked(tmp_path, sent):
    _configure({"event": "prompt.send", "command": _script(tmp_path, "sys.exit(2)\n")})
    r = client.post("/api/instances/w/send", json={"text": "draft", "submit": False})
    assert r.status_code == 200 and sent.texts == ["draft"]


# --------------------------------------------------------------------------- #
# the create route
# --------------------------------------------------------------------------- #
def test_create_denied_before_anything_is_made(tmp_path, monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    seen = tmp_path / "doc.json"
    cmd = _script(
        tmp_path,
        'd = json.load(sys.stdin)\nopen(%r, "w").write(json.dumps(d))\nprint(json.dumps({"decision": "deny", "reason": "ask the lead"}))\n'
        % str(seen),
    )
    _configure({"event": "session.create", "command": cmd})
    folder = tmp_path / "not-made-yet"
    r = client.post(
        "/api/instances",
        json={
            "title": "g1",
            "repo_path": str(folder),
            "prompt": "do the thing",
            "start_anyway": True,
            "create_folder": True,
        },
    )
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["reason"] == "guard_denied" and "ask the lead" in body["error"]
    assert body["guard"]["event"] == "session.create"
    assert "g1" not in server.ENGINE.instances
    assert not folder.exists()  # refused before the folder was made
    doc = json.loads(seen.read_text())
    assert doc["event"] == "session.create" and doc["title"] == "g1"
    assert doc["prompt"] == "do the thing" and doc["source"] == "person"


def test_agent_launch_deny_at_create(tmp_path, monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {})
    _configure(
        {
            "event": "agent.launch",
            "command": _script(
                tmp_path, 'print("not this agent", file=sys.stderr)\nsys.exit(2)\n'
            ),
        }
    )
    r = client.post(
        "/api/instances",
        json={"title": "g2", "repo_path": str(tmp_path / "nf"), "start_anyway": True},
    )
    assert r.status_code == 403
    assert (
        r.json()["guard"]["event"] == "agent.launch"
        and "not this agent" in r.json()["error"]
    )
