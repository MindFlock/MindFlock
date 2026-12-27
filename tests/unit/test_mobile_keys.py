"""The phone's smart keys (backend/web/core/mobile_keys.py + GET /keys).

The meaning of each key comes from the provider's data — its working-status
hint for Stop, its dialog parse for Yes / Always / No — never from a table of
CLIs. The route test runs the REAL providers over a golden Claude screen with
tmux stubbed at the seam, like test_answer_dialog_id.py.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import agent_io, mobile_keys, proc
from backend.web.server import app

client = TestClient(app)
DATA = Path(__file__).parent / "data" / "dialogs"


def test_stop_comes_from_the_providers_own_interrupt_hint():
    assert mobile_keys.interrupt_key([r"(?i)esc to interrupt"])["keys"] == ["Escape"]
    assert mobile_keys.interrupt_key([r"(?i)esc\s+interrupt"])["hint"] == "Esc"
    goose = mobile_keys.interrupt_key([r"\(Ctrl\+C to interrupt\)"])
    assert goose["keys"] == ["C-c"] and goose["bytes"] == "\x03"
    assert goose["hint"] == "Ctrl+C" and goose["declared"] is True
    # A hint that names the key without the verb still names the key.
    assert mobile_keys.interrupt_key([r"(?i)\bWorking\b.{0,6}\besc\b"])["keys"] == [
        "Escape"
    ]
    # "escape" inside another word is not the key.
    none = mobile_keys.interrupt_key([r"Waiting for \S"])
    assert none["declared"] is False and none["keys"] == ["Escape"]


def test_every_shipped_provider_gets_a_stop_key():
    for name in (
        "claude",
        "codex",
        "opencode",
        "cline",
        "goose",
        "copilot",
        "antigravity",
    ):
        stop = mobile_keys.key_map(name)["stop"]
        assert stop["declared"] is True, name
    assert mobile_keys.key_map("goose")["stop"]["hint"] == "Ctrl+C"
    # No declared hint (aider) or an unknown program: Escape, said so.
    assert mobile_keys.key_map("aider")["stop"]["declared"] is False
    assert mobile_keys.key_map("no-such-cli")["stop"]["hint"] == "Esc"


def test_without_a_dialog_the_one_key_is_stop_over_the_terminal():
    m = mobile_keys.key_map("claude", None)
    assert m["provider"] == "claude" and m["dialog"] is None
    assert [k["id"] for k in m["keys"]] == ["stop"]
    assert m["keys"][0]["send"] == "pty" and m["keys"][0]["meaning"] == "Stop"


DIALOG = {
    "id": "abc123",
    "kind": "dialog",
    "parsed": True,
    "question": "Do you want to proceed?",
    "options": [
        {"key": "1", "label": "Yes", "kind": "yes"},
        {
            "key": "2",
            "label": "Yes, and don't ask again for git commands",
            "kind": "always",
        },
        {
            "key": "3",
            "label": "No, and tell Claude what to do differently (esc)",
            "kind": "no",
            "keys": ["Down", "Down", "Enter"],
        },
    ],
}


def test_a_dialog_turns_the_keys_into_its_options_meaning_first():
    m = mobile_keys.key_map("claude", DIALOG)
    assert m["dialog"] == {
        "id": "abc123",
        "kind": "dialog",
        "question": "Do you want to proceed?",
        "command": "",
        "multi": False,
    }
    assert [(k["meaning"], k["hint"], k["send"]) for k in m["keys"]] == [
        ("Yes", "1", "answer"),
        ("Always", "2", "answer"),
        ("No", "↓ ↓ Enter", "answer"),
    ]
    assert m["keys"][2]["keys"] == ["Down", "Down", "Enter"]
    assert m["keys"][1]["label"].startswith("Yes, and don't ask")


def test_a_question_keeps_its_own_labels_and_drops_the_free_text_row():
    q = {
        "id": "q1",
        "kind": "select",
        "parsed": True,
        "multi": True,
        "options": [
            {
                "key": "1",
                "label": "Postgres, the database we already run",
                "kind": "other",
            },
            {"key": "2", "label": "SQLite", "kind": "other"},
            {"key": "3", "label": "Type something", "kind": "text"},
        ],
    }
    m = mobile_keys.key_map("claude", q)
    assert [k["meaning"] for k in m["keys"]] == [
        "Postgres, the database we a…",
        "SQLite",
    ]
    assert m["dialog"]["multi"] is True


def test_an_unparsed_or_optionless_dialog_is_stop_alone():
    assert mobile_keys.key_map("claude", dict(DIALOG, parsed=False))["dialog"] is None
    assert (
        mobile_keys.key_map("claude", dict(DIALOG, options=[]))["keys"][0]["id"]
        == "stop"
    )


# --- the route ------------------------------------------------------------- #
class _Inst:
    def __init__(self, title, program="claude"):
        self.Title = title
        self.Program = program

    def GetWorktreePath(self):  # noqa: N802
        return "/tmp/wt"


@pytest.fixture
def env(monkeypatch):
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    screen = (DATA / "claude_bash.screen.txt").read_text(encoding="utf-8")
    calls: list = []

    def tmux(args, *, timeout, **kw):
        calls.append(list(args))
        if args[1] == "has-session":
            return subprocess.CompletedProcess(args, 0)
        if args[1] == "capture-pane":
            return subprocess.CompletedProcess(args, 0, screen, "")
        raise AssertionError("unexpected tmux call %r" % (args,))

    monkeypatch.setattr(server, "_run_capped", tmux)
    monkeypatch.setattr(proc, "run_capped", tmux)
    monkeypatch.setattr(server, "_live_session_name", lambda n: n)
    monkeypatch.setattr(agent_io.time, "sleep", lambda s: None)
    state = SimpleNamespace(activity="clarify")
    monkeypatch.setattr(server, "_agent_activity", lambda i, t: state.activity)
    return SimpleNamespace(instances=instances, state=state, calls=calls)


def test_route_serves_the_dialog_options_from_the_real_parser(env):
    env.instances["s"] = _Inst("s")
    j = client.get("/api/instances/s/keys").json()
    assert j["provider"] == "claude"
    assert j["dialog"] and j["dialog"]["id"]
    kinds = [k["kind"] for k in j["keys"]]
    assert "yes" in kinds and "no" in kinds
    assert all(k["send"] == "answer" for k in j["keys"])
    # The id is the one GET /dialog hands out, so /answer accepts it.
    assert j["dialog"]["id"] == client.get("/api/instances/s/dialog").json()["id"]


def test_route_without_dialog_reads_no_screen(env):
    env.instances["s"] = _Inst("s")
    env.state.activity = "working"
    j = client.get("/api/instances/s/keys", params={"dialog": "0"}).json()
    assert [k["id"] for k in j["keys"]] == ["stop"]
    assert not any(c[1] == "capture-pane" for c in env.calls)


def test_route_unknown_session_is_404(env):
    assert client.get("/api/instances/nope/keys").status_code == 404
