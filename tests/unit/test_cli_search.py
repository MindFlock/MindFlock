"""`mindflock search` — the CLI side of session search (docs/cli.md). The
server is faked at the ``backend.client`` seam, as test_cli_flights does."""

from __future__ import annotations

import json
import urllib.parse

import pytest

from backend import cli, client


@pytest.fixture
def server(monkeypatch):
    state = {"gets": [], "search": None, "handoff": None}

    def get(base, path, timeout=30.0):
        state["gets"].append(path)
        parsed = urllib.parse.urlsplit(path)
        q = dict(urllib.parse.parse_qsl(parsed.query))
        if parsed.path == "/api/session-search":
            return state["search"](q)
        if parsed.path == "/api/session-handoff":
            return state["handoff"](q)
        raise AssertionError(path)

    monkeypatch.setattr(
        client, "probe", lambda base, timeout=1.0: {"default_program": "claude"}
    )
    monkeypatch.setattr(client, "get", get)
    monkeypatch.delenv("MINDFLOCK_HOST", raising=False)
    monkeypatch.delenv("MINDFLOCK_PORT", raising=False)
    return state


ON = {"enabled": True, "available": True}


def test_registered_under_sessions(capsys):
    assert cli._SESSION_COMMANDS["search"] is cli._cmd_search
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    assert "  search " in out.split("Sessions:")[1].split("This computer:")[0]


def test_prints_results_with_how_to_open(server, capsys):
    seen = {}

    def search(q):
        seen.update(q)
        return {
            "status": ON,
            "results": [
                {
                    "key": 3,
                    "title": "pay-fix",
                    "repo": "shop",
                    "branch": "fix/pay",
                    "provider": "claude",
                    "updated_at": "2026-12-01T10:00:00+00:00",
                    "state": "closed",
                    "snippet": "retry   twice",
                    "open": {
                        "kind": "reopen",
                        "title": "pay-fix",
                        "closed_id": "pay-fix-1",
                    },
                },
                {
                    "key": 4,
                    "title": "gone-one",
                    "state": "gone",
                    "snippet": "",
                    "open": {
                        "kind": "resume",
                        "folder": "/wt/g",
                        "command": "codex resume abc",
                    },
                },
            ],
        }

    server["search"] = search
    assert cli.main(["search", "retry", "payment", "--limit", "5", "--newest"]) == 0
    assert seen == {"q": "retry payment", "limit": "5", "sort": "newest"}
    out = capsys.readouterr().out
    assert "[3] pay-fix  shop · fix/pay · claude · 2026-12-01 · closed" in out
    assert "    retry twice" in out
    assert "open: mindflock reopen pay-fix" in out
    assert "resume: cd /wt/g && codex resume abc" in out


def test_off_says_how_to_turn_it_on(server, capsys):
    server["search"] = lambda q: {
        "status": {"enabled": False, "available": True},
        "results": [],
    }
    assert cli.main(["search", "x"]) == 1
    assert "Session search is off" in capsys.readouterr().err


def test_handoff_and_json(server, capsys):
    server["handoff"] = lambda q: {"prompt": "Continue %s %s" % (q["key"], q["form"])}
    assert cli.main(["search", "--handoff", "7", "--full"]) == 0
    assert capsys.readouterr().out.strip() == "Continue 7 full"
    server["search"] = lambda q: {"status": ON, "results": []}
    assert cli.main(["search", "nothing", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["results"] == []
    assert cli.main(["search"]) == 2
