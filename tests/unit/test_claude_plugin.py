"""The Claude Code plugin marketplace this repo is (``.claude-plugin/``,
``plugins/mindflock/``), and the MCP server's stand-down when the plugin's
copy starts inside a session MindFlock launched (docs/mcp.md, "Add it from
inside Claude Code")."""

from __future__ import annotations

import io
import json
import os
import types

import pytest

from backend.mcp import PLUGIN_ENV, _plugin_stands_down, build_server
from backend.mcp.agent_cli import SERVER_PORT_ENV
from backend.mcp.identity import Identity

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _json(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as fh:
        return json.load(fh)


def _tmux(name):
    def run(cmd, **kw):
        return types.SimpleNamespace(returncode=0, stdout=name + "\n")

    return run


# --------------------------------------------------------------------------- #
# The files
# --------------------------------------------------------------------------- #
def test_marketplace_lists_the_plugin_directory():
    market = _json(".claude-plugin", "marketplace.json")
    assert market["name"] == "mindflock" and market["owner"]["name"]
    (entry,) = market["plugins"]
    source = entry["source"]
    assert source.startswith("./") and ".." not in source
    manifest = _json(source, ".claude-plugin", "plugin.json")
    # Claude Code installs by the entry's name and reads the manifest's.
    assert manifest["name"] == entry["name"] == "mindflock"


def test_plugin_server_entry_grants_nothing_extra():
    """The entry is `mindflock mcp` as an outside client runs it: no scope,
    no host, no token — only the marker that makes it stand down inside a
    MindFlock session, and the timeout sized for the 1500 s waits."""
    servers = _json("plugins", "mindflock", ".mcp.json")["mcpServers"]
    assert list(servers) == ["mindflock"]
    entry = servers["mindflock"]
    assert entry["command"] == "mindflock" and entry["args"] == ["mcp"]
    assert entry["env"] == {PLUGIN_ENV: "1"}
    assert entry["timeout"] > 1500 * 1000


# --------------------------------------------------------------------------- #
# The stand-down
# --------------------------------------------------------------------------- #
def test_plugin_copy_outside_mindflock_serves_the_tools():
    srv = build_server(stdin=io.BytesIO(), stdout=io.BytesIO(), env={PLUGIN_ENV: "1"})
    assert "whoami" in srv.tools and "spawn_session" in srv.tools
    assert srv.instructions


@pytest.mark.parametrize(
    "extra",
    [{SERVER_PORT_ENV: "8765"}, {"MINDFLOCK_SESSION_TITLE": "orch"}],
)
def test_plugin_copy_inside_a_session_serves_nothing(extra):
    env = {PLUGIN_ENV: "1", **extra}
    srv = build_server(stdin=io.BytesIO(), stdout=io.BytesIO(), env=env)
    assert srv.tools == {} and not srv.instructions


def test_without_the_marker_a_session_keeps_its_tools():
    """A server registered by hand, or the one MindFlock attaches, is not the
    plugin's: it serves as before inside a session."""
    env = {SERVER_PORT_ENV: "8765", "MINDFLOCK_SESSION_TITLE": "orch"}
    srv = build_server(stdin=io.BytesIO(), stdout=io.BytesIO(), env=env)
    assert "whoami" in srv.tools


@pytest.mark.parametrize(
    "tmux_name, expected",
    [("mindflock_orch", True), ("mindflock_orch_sh", True), ("work", False)],
)
def test_stand_down_reads_the_tmux_session(tmux_name, expected):
    env = {PLUGIN_ENV: "1", "TMUX": "/tmp/tmux-1/default,1,0", "TMUX_PANE": "%1"}
    identity = Identity(env, run=_tmux(tmux_name))
    assert _plugin_stands_down(env, identity) is expected


def test_stand_down_needs_the_marker_set_to_one():
    for value in ("", "0", "true"):
        env = {PLUGIN_ENV: value, SERVER_PORT_ENV: "8765"}
        assert not _plugin_stands_down(env, Identity(env))
