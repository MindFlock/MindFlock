"""``mindflock agent <tool>`` / ``mindflock guide`` (backend.mcp.agent_cli).

The CLI must run the MCP server's OWN tools, schemas, identity and policy:
listing and help come from the tool registry, arguments go through the
server's validator, and every call here runs against the in-memory MindFlock
API the MCP tool tests use (tests/unit/_mcp_fakes.py) — never a real server,
never the real ~/.mindflock (MINDFLOCK_HOME points at tmp_path).
"""

from __future__ import annotations

import io
import json
import subprocess

import pytest

from backend.mcp import agent_cli
from backend.mcp.tools import INSTRUCTIONS, Toolbox
from tests.unit._mcp_fakes import FakeFlockApi, row


def _tree():
    return [
        row("orch"),
        row("w1", parent="orch", spawned=True),
        row("w2", parent="orch", spawned=True),
        row("other"),
    ]


def _no_tmux(*a, **k):  # pragma: no cover — a test that needs tmux passes its own
    raise AssertionError("tmux must not be consulted here")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "home"))
    for var in ("MINDFLOCK_MCP_SCOPE", "MINDFLOCK_MCP_MODE", "MINDFLOCK_PORT"):
        monkeypatch.delenv(var, raising=False)


def run(argv, api=None, env=None, stdin="", tmux=_no_tmux):
    """(exit code, stdout, parsed stderr or None)."""
    out, err = io.StringIO(), io.StringIO()
    code = agent_cli.agent_main(
        argv,
        env={} if env is None else env,
        stdin=io.StringIO(stdin),
        stdout=out,
        stderr=err,
        api=api,
        run=tmux,
    )
    text = err.getvalue().strip()
    return code, out.getvalue(), (json.loads(text) if text else None)


ME = {"MINDFLOCK_SESSION_TITLE": "orch"}


# --------------------------------------------------------------------------- #
# list / help
# --------------------------------------------------------------------------- #
def test_list_names_every_mcp_tool_with_its_arguments():
    code, out, err = run(["--list"])
    assert code == 0 and err is None
    tools, _ = agent_cli.build_toolset({}, resolve=False)
    assert len(tools) == 49
    for name in tools:
        assert "\n" + name + " " in "\n" + out, name
    assert "--titles" in out and "--timeout-s" in out
    assert "--to*" in out and "* = required" in out
    # No argument = the list too.
    assert run([])[1] == out


def test_list_json_is_the_mcp_definitions():
    code, out, _ = run(["--list", "--format", "json"])
    defs = json.loads(out)
    assert code == 0 and len(defs) == 49
    spawn = next(d for d in defs if d["name"] == "spawn_session")
    assert "prompt" in spawn["inputSchema"]["properties"]
    assert "x-wrap-scalar" not in json.dumps(defs)  # public schemas only


def test_tool_help_shows_description_and_generated_flags():
    code, out, err = run(["wait_for_session", "--help"])
    assert code == 0 and err is None
    assert out.startswith("usage: mindflock agent wait_for_session")
    assert "Block until the given sessions are done" in out
    for flag in ("--titles", "--timeout-s", "--return-on-message", "--json"):
        assert flag in out
    # Dashes in the tool name work too, and the global --help form.
    assert run(["wait-for-session", "--help"])[1] == out
    assert run(["--help", "wait_for_session"])[1] == out


def test_top_help():
    code, out, _ = run(["--help"])
    assert code == 0 and "mindflock agent --list" in out


def test_no_tool_property_shadows_a_cli_option():
    tools, _ = agent_cli.build_toolset({}, resolve=False)
    for tool in tools.values():
        props = tool.input_schema.get("properties") or {}
        assert not set(props) & set(agent_cli.RESERVED), tool.name
        for name in props:
            assert "no_" + name not in props, (tool.name, name)


# --------------------------------------------------------------------------- #
# calls
# --------------------------------------------------------------------------- #
def test_read_tool_prints_the_json_result():
    api = FakeFlockApi(_tree())
    code, out, err = run(["whoami"], api=api, env=ME)
    assert code == 0 and err is None
    res = json.loads(out)
    assert res["session"]["title"] == "orch" and res["external"] is False
    assert res["children"] == ["w1", "w2"]
    code, out, _ = run(["list_sessions", "--limit", "2"], api=api, env=ME)
    assert code == 0 and len(json.loads(out)["sessions"]) == 2


def test_mutating_tool_runs_the_handler():
    api = FakeFlockApi(_tree())
    code, out, err = run(
        ["send_message", "--to", "w1", "--to", "w2", "--text", "rebase on main"],
        api=api,
        env=ME,
    )
    assert code == 0 and err is None
    res = json.loads(out)
    assert sorted(api.mail) == ["w1", "w2"]
    assert api.mail["w1"][0]["text"] == "rebase on main"
    assert api.mail["w1"][0]["from"] == "orch"
    assert res  # the tool's own result object


def test_json_args_and_flags_merge():
    api = FakeFlockApi(_tree())
    code, _, err = run(
        [
            "send_message",
            "--json",
            '{"to": ["w1"], "text": "from json"}',
            "--text",
            "flag wins",
        ],
        api=api,
        env=ME,
    )
    assert code == 0, err
    assert api.mail["w1"][0]["text"] == "flag wins"
    code, _, err = run(
        ["send_message", "--json", "-"],
        api=api,
        env=ME,
        stdin='{"to": "w2", "text": "via stdin"}',
    )
    assert code == 0, err
    assert api.mail["w2"][0]["text"] == "via stdin"


def test_spawn_kill_across_calls_keeps_what_this_caller_spawned(tmp_path):
    """An external caller manages what IT spawned; one CLI call is one
    process, so that memory must survive between calls."""
    api = FakeFlockApi(_tree())
    api.created_status = "running"
    code, out, err = run(
        ["spawn_session", "--prompt", "p", "--repo-path", str(tmp_path)], api=api
    )
    assert code == 0, err
    title = json.loads(out)["title"]
    memory = tmp_path / "home" / "agent_cli"
    assert len(list(memory.glob("*.json"))) == 1
    code, out, err = run(["kill_session", "--title", title], api=api)
    assert code == 0, err
    # Without that memory the next call would not know it spawned it.
    code, out, err = run(
        ["spawn_session", "--prompt", "p", "--repo-path", str(tmp_path)], api=api
    )
    second = json.loads(out)["title"]
    for f in memory.glob("*.json"):
        f.unlink()
    code, _, err = run(["kill_session", "--title", second], api=api)
    assert code == 1 and "spawned" in err["error"]
    assert ("POST", "/api/instances/%s/close" % title, {}) in [
        (m, p, pl or {}) for m, p, pl in api.calls
    ]


def test_scope_refusals_exit_1_with_a_json_error():
    api = FakeFlockApi(_tree())
    code, out, err = run(
        ["--scope", "readonly", "send_message", "--to", "w1", "--text", "x"],
        api=api,
        env=ME,
    )
    assert code == 1 and out == ""
    assert err["kind"] == "tool_error" and err["tool"] == "send_message"
    assert "readonly" in err["error"]
    assert api.mail == {}
    # children scope: "other" is not orch's to close.
    code, _, err = run(["kill_session", "--title", "other"], api=api, env=ME)
    assert code == 1 and err["kind"] == "tool_error"
    assert any(r["title"] == "other" for r in api.rows)


def test_inside_a_session_it_cannot_resolve_it_fails_closed():
    """A shell in a MindFlock tmux session whose row is gone must not become
    an all-powerful external client: readonly, like an attached MCP."""

    def tmux(argv, **kw):
        assert argv[:2] == ["tmux", "display-message"]
        return subprocess.CompletedProcess(argv, 0, stdout="mindflock_ghost\n")

    env = {"TMUX": "/tmp/tmux-x/default,1,0", "TMUX_PANE": "%7"}
    api = FakeFlockApi(_tree())
    code, out, _ = run(["whoami"], api=api, env=env, tmux=tmux)
    assert code == 0 and json.loads(out)["scope"] == "readonly"
    code, _, err = run(
        ["send_message", "--to", "w1", "--text", "x"], api=api, env=env, tmux=tmux
    )
    assert code == 1 and "readonly" in err["error"]


def test_resolves_its_session_from_the_tmux_pane():
    def tmux(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout="mindflock_w1\n")

    env = {"TMUX": "/tmp/tmux-x/default,1,0", "TMUX_PANE": "%3"}
    code, out, _ = run(["whoami"], api=FakeFlockApi(_tree()), env=env, tmux=tmux)
    res = json.loads(out)
    assert code == 0 and res["session"]["title"] == "w1" and res["parent"] == "orch"


# --------------------------------------------------------------------------- #
# bad arguments
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "argv, needle",
    [
        (["get_session"], "missing required argument 'title'"),
        (["get_session", "--title", "w1", "--bogus", "1"], "unrecognized arguments"),
        (["read_output", "--title", "w1", "--view", "nope"], "view must be one of"),
        (["wait_for_session", "--titles", "w1", "--timeout-s", "soon"], "timeout_s"),
        (["send_message", "--json", "{not json"], "--json is not valid JSON"),
        (["send_message", "--json", "[1]"], "JSON object"),
    ],
)
def test_bad_args_exit_2_with_a_json_error(argv, needle):
    api = FakeFlockApi(_tree())
    code, out, err = run(argv, api=api, env=ME)
    assert code == 2 and out == ""
    assert err["kind"] == "invalid_arguments" and needle in err["error"]
    assert not any(m == "POST" for m, _p, _ in api.calls)


def test_unknown_tool_and_unknown_global_option():
    code, _, err = run(["nope"])
    assert code == 2 and err["kind"] == "unknown_tool" and "--list" in err["error"]
    code, _, err = run(["--frobnicate"])
    assert code == 2 and err["kind"] == "usage"


def test_flag_values_become_the_json_an_mcp_client_sends():
    tools, _ = agent_cli.build_toolset({}, resolve=False)
    wait = tools["wait_for_session"]
    args = agent_cli.parse_tool_args(
        wait,
        [
            "--titles",
            "a",
            "--titles",
            "b",
            "--timeout-s",
            "30",
            "--no-return-on-message",
        ],
        io.StringIO(),
    )
    assert args == {"titles": ["a", "b"], "timeout_s": 30, "return_on_message": False}
    args = agent_cli.parse_tool_args(
        wait, ["--titles", '["a", "b"]', "--return-on-message"], io.StringIO()
    )
    assert args == {"titles": ["a", "b"], "return_on_message": True}
    report = tools["report_result"]
    args = agent_cli.parse_tool_args(
        report,
        [
            "--status",
            "done",
            "--summary",
            "s",
            "--claims",
            '[{"text": "t", "evidence": "e", "how": "h"}]',
        ],
        io.StringIO(),
    )
    assert args["claims"] == [{"text": "t", "evidence": "e", "how": "h"}]
    # A string-or-list argument given once stays a string.
    send = tools["send_message"]
    args = agent_cli.parse_tool_args(
        send, ["--to", "parent", "--text", "x"], io.StringIO()
    )
    assert args["to"] == "parent"


def test_tool_crash_and_interrupt(monkeypatch):
    def boom(self, args, ctx):
        raise RuntimeError("kaput")

    monkeypatch.setattr(Toolbox, "whoami", boom)
    code, _, err = run(["whoami"], api=FakeFlockApi(_tree()), env=ME)
    assert code == 1 and err["kind"] == "internal" and "kaput" in err["error"]
    assert "mindflock agent report_issue" in err["hint"]

    def interrupted(self, args, ctx):
        raise KeyboardInterrupt

    monkeypatch.setattr(Toolbox, "whoami", interrupted)
    code, _, err = run(["whoami"], api=FakeFlockApi(_tree()), env=ME)
    assert code == 130 and err["kind"] == "interrupted"


# --------------------------------------------------------------------------- #
# which server
# --------------------------------------------------------------------------- #
def test_server_port_from_the_tmux_servers_environment():
    seen = []

    def tmux(argv, **kw):
        seen.append(argv[-1])
        if argv[-1] == "UVICORN_PORT":
            return subprocess.CompletedProcess(argv, 0, stdout="UVICORN_PORT=9000\n")
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="unknown")

    assert agent_cli._tmux_server_port(tmux) == 9000
    assert seen == ["MINDFLOCK_SERVER_PORT", "UVICORN_PORT"]


def test_explicit_address_wins_and_outside_a_session_nothing_is_probed():
    from backend.mcp.identity import Identity

    ident = Identity({"MINDFLOCK_PORT": "9100"}, run=_no_tmux)
    assert (
        agent_cli._pick_port(ident, {"MINDFLOCK_PORT": "9100"}, None, None, _no_tmux)
        is None
    )
    assert agent_cli._pick_port(ident, {}, None, 9200, _no_tmux) == 9200
    outside = Identity({}, run=_no_tmux)
    assert agent_cli._pick_port(outside, {}, None, None, _no_tmux) is None


def _ports_answering(monkeypatch, answering, listing):
    """Stub discovery: ``answering`` ports answer; ``listing`` ones list this
    session. Returns the list of ports probed."""
    from backend import client

    probed = []

    def discover(host, port, env):
        port = port or client.DEFAULT_PORT
        probed.append(port)
        if port not in answering:
            raise client.ServerNotFound("down")
        return "http://127.0.0.1:%d" % port

    monkeypatch.setattr(client, "discover", discover)
    monkeypatch.setattr(
        agent_cli,
        "_lists_session",
        lambda base, name: int(base.rsplit(":", 1)[1]) in listing,
    )
    return probed


def _in_tmux(name="mindflock_w1", tmux_port=None):
    from backend.mcp.identity import Identity

    def run(argv, **kw):
        if argv[1] == "display-message":
            return subprocess.CompletedProcess(argv, 0, stdout=name + "\n")
        if tmux_port and argv[-1] == "UVICORN_PORT":
            return subprocess.CompletedProcess(
                argv, 0, stdout="UVICORN_PORT=%d\n" % tmux_port
            )
        return subprocess.CompletedProcess(argv, 1, stdout="")

    env = {"TMUX": "/tmp/tmux-x/default,1,0", "TMUX_PANE": "%1"}
    return Identity(env, run=run), run


def test_the_exported_server_port_wins_over_the_tmux_lookup(monkeypatch):
    ident, _run = _in_tmux(tmux_port=9000)

    def no_tmux_env(argv, **kw):
        assert argv[1] != "show-environment", "the exported port made it moot"
        return _run(argv, **kw)

    env = {agent_cli.SERVER_PORT_ENV: "9300"}
    probed = _ports_answering(monkeypatch, {9300, 9000, 8765}, {9300, 9000})
    assert agent_cli._pick_port(ident, env, None, None, no_tmux_env) == 9300
    assert probed == [9300]


def test_a_stale_exported_port_falls_back_to_tmux_then_default(monkeypatch):
    env = {agent_cli.SERVER_PORT_ENV: "9300"}
    ident, run = _in_tmux(tmux_port=9000)
    probed = _ports_answering(monkeypatch, {9000, 8765}, {9000})
    assert agent_cli._pick_port(ident, env, None, None, run) == 9000
    assert probed == [9300, 9000]
    # Answering but not listing this session: the default that does.
    ident, run = _in_tmux(tmux_port=9000)
    probed = _ports_answering(monkeypatch, {9300, 9000, 8765}, {8765})
    assert agent_cli._pick_port(ident, env, None, None, run) == 8765
    assert probed == [9300, 9000, 8765]


def test_the_exported_port_outside_tmux_is_used_when_it_answers(monkeypatch):
    from backend.mcp.identity import Identity

    env = {agent_cli.SERVER_PORT_ENV: "9300"}
    _ports_answering(monkeypatch, {9300}, set())
    assert (
        agent_cli._pick_port(Identity(env, run=_no_tmux), env, None, None, _no_tmux)
        == 9300
    )
    # MINDFLOCK_PORT still beats it (every mindflock command's override).
    env2 = dict(env, MINDFLOCK_PORT="9400")
    assert agent_cli._pick_port(Identity(env2), env2, None, None, _no_tmux) is None


def test_the_exported_port_marks_a_session_caller_fail_closed():
    """Only a session's processes carry it: one that cannot say which session
    it is runs readonly, like an attached MCP."""
    env = {agent_cli.SERVER_PORT_ENV: "9300"}
    code, out, _ = run(["whoami"], api=FakeFlockApi(_tree()), env=env)
    assert code == 0 and json.loads(out)["scope"] == "readonly"


# --------------------------------------------------------------------------- #
# mindflock guide
# --------------------------------------------------------------------------- #
def _guide(argv):
    out, err = io.StringIO(), io.StringIO()
    code = agent_cli.guide_main(argv, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_guide_is_the_mcp_instructions_spelled_for_a_shell():
    code, text, _ = _guide([])
    assert code == 0
    body = agent_cli.cli_text(INSTRUCTIONS)
    for line in body.splitlines():
        assert line in text, line  # `all` drops no line of the instructions
    assert "mcp__mindflock__" not in text
    assert "`mindflock agent send_message`" in text
    assert "mindflock agent --list" in text


def test_guide_topics():
    _, worker, _ = _guide(["worker"])
    _, orch, _ = _guide(["orchestrator"])
    assert "WORKER (whoami has a parent)" in worker and "ORCHESTRATOR" not in worker
    assert "mindflock agent report_result --status done" in worker
    assert "ORCHESTRATOR" in orch and "WORKER (whoami" not in orch
    assert "spawn_session" in orch and "wait_for_session" in orch
    for text in (worker, orch):
        assert "Person must act" in text  # the common lines go to both
    code, listing, _ = _guide(["--list"])
    assert code == 0 and "worker" in listing and "orchestrator" in listing
    code, _, err = _guide(["nope"])
    assert code == 2 and json.loads(err)["kind"] == "usage"


def test_every_instructions_section_is_known():
    """A rewrite of INSTRUCTIONS that renames a section would silently file
    it under the section above; this names the drift instead."""
    starts = [p for p, _s in agent_cli._SECTION_PREFIXES]
    for prefix in starts:
        assert any(
            line.startswith(prefix) for line in INSTRUCTIONS.splitlines()
        ), prefix
    for line in INSTRUCTIONS.splitlines():
        assert (
            any(line.startswith(p) for p in starts)
            or line[:2] in {"%d." % n for n in range(1, 10)}
            or line.startswith("needs_input")
        ), line


def test_main_cli_dispatches_agent_and_guide(capsys):
    from backend import cli

    assert cli.main(["guide", "worker"]) == 0
    assert "report_result" in capsys.readouterr().out
    assert cli.main(["agent", "--list"]) == 0
    assert "spawn_session" in capsys.readouterr().out
    assert cli.main(["agent", "nope"]) == 2
    assert json.loads(capsys.readouterr().err)["kind"] == "unknown_tool"
