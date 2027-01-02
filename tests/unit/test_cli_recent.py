"""``mindflock recent``, ``mindflock put-away TITLE`` and ``mindflock reopen``
with no title (the cleanup walk: the CLI had no way to list Recently closed
and no Put away for one closed session)."""

from __future__ import annotations

import datetime
import json
import os
import sys

import pytest

from backend import cli, cli_leftovers, cli_recent, client

NOW = 1_800_000_000.0


def iso(ago_s: float) -> str:
    return datetime.datetime.fromtimestamp(
        NOW - ago_s, tz=datetime.timezone.utc
    ).isoformat()


HOME = os.path.expanduser("~")
WT = os.path.join(HOME, ".mindflock", "worktrees", "u")

ROWS = [
    # Oldest first here: the list sorts newest first.
    {
        "source": "closed",
        "id": "g1",
        "title": "gone-one",
        "closed_at": iso(3 * 86400),
        "path": WT + "/gone",
        "exists": False,
        "wiped": True,
        "in_trash": False,
    },
    {
        "source": "closed",
        "id": "t1",
        "title": "trashed",
        "closed_at": iso(2 * 86400),
        "path": WT + "/trashed",
        "exists": False,
        "wiped": True,
        "in_trash": True,
    },
    {
        "source": "closed",
        "id": "p1",
        "title": "put-away-git",
        "closed_at": iso(86400),
        "path": WT + "/pag",
        "exists": True,
        "tidied": True,
    },
    {
        "source": "closed",
        "id": "p2",
        "title": "put-away-held",
        "closed_at": iso(7200),
        "path": WT + "/pah",
        "exists": True,
        "tidied": True,
    },
    {
        "source": "closed",
        "id": "d1",
        "title": "deleted",
        "closed_at": iso(3600),
        "path": WT + "/del",
        "exists": True,
        "wiped": True,
        "held": True,
    },
    {
        "source": "closed",
        "id": "h0",
        "title": "docs",
        "closed_at": iso(600),
        "path": WT + "/docs-old",
        "exists": True,
    },
    {
        "source": "closed",
        "id": "h1",
        "title": "docs",
        "closed_at": iso(120),
        "path": WT + "/docs",
        "exists": True,
    },
    {
        "source": "closed",
        "id": "i1",
        "title": "mine",
        "closed_at": iso(30),
        "path": HOME + "/src/mine",
        "exists": True,
        "in_place": True,
    },
    {"source": "disk", "id": "disk:/x", "title": "", "path": "/x", "exists": True},
]
HELD = {
    "held": {
        "items": [{"id": "a", "path": WT + "/pah"}, {"id": "b", "path": WT + "/del"}]
    }
}


@pytest.fixture()
def api(monkeypatch):
    posted = []
    monkeypatch.setattr(cli_leftovers, "_clock", lambda: NOW)
    monkeypatch.setattr(client, "discover", lambda *a, **k: "http://127.0.0.1:1")

    def get(base, path, timeout=None):
        if path == "/api/recent":
            return {"rows": ROWS}
        if path == "/api/leftovers":
            return HELD
        raise AssertionError(path)

    monkeypatch.setattr(client, "get", get)
    monkeypatch.setattr(
        client,
        "post",
        lambda base, path, payload=None, timeout=None: posted.append(path)
        or {"ok": True},
    )
    return posted


def test_recent_lists_each_closed_session_when_and_where_its_folder_is(api, capsys):
    assert cli.main(["recent"]) == 0
    out = capsys.readouterr().out
    lines = [ln.split() for ln in out.splitlines() if ln.startswith("  ")]
    assert [ln[0] for ln in lines] == [
        "mine",
        "docs",
        "docs",
        "deleted",
        "put-away-held",
        "put-away-git",
        "trashed",
        "gone-one",
    ]  # newest first; the on-disk row is not a closed session
    assert "Recently closed: 8 sessions." in out
    assert "closed 2 min ago" in out and "~/.mindflock/worktrees/u/docs" in out
    assert "~/src/mine (in place)" in out
    by = {
        ln.split()[0]: ln
        for ln in out.splitlines()
        if ln.startswith("  ") and "docs" not in ln
    }
    assert by["deleted"].endswith("in Left over")
    assert by["put-away-held"].endswith("in Left over")  # Left over lists it
    assert by["put-away-git"].endswith("put away; Reopen makes it again from git")
    assert by["trashed"].endswith("in the Trash")
    assert by["gone-one"].endswith("gone")
    assert "closed 3 days ago" in by["gone-one"]
    assert "mindflock reopen TITLE" in out and "mindflock put-away TITLE" in out


def test_a_server_that_does_not_say_in_trash_is_not_read_as_gone():
    row = {"exists": False, "wiped": True}
    assert cli_recent.where(row, set()) == "in the Trash or gone"
    assert cli_recent.where(dict(row, in_trash=False), set()) == "gone"
    assert cli_recent.where(dict(row, in_trash=True), set()) == "in the Trash"


def test_recent_json(api, capsys):
    assert cli.main(["recent", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert [g["id"] for g in got][:2] == ["i1", "h1"]
    t = next(g for g in got if g["id"] == "t1")
    assert t["where"] == "in the Trash" and t["reopenable"] is False


def test_reopen_with_no_title_lists_what_can_be_reopened(api, capsys):
    assert cli.main(["reopen"]) == 0
    out = capsys.readouterr().out
    assert "Can be reopened:" in out and "Reopen one: mindflock reopen TITLE" in out
    assert "deleted" in out and "put-away-git" in out
    assert "trashed" not in out and "gone-one" not in out
    assert api == []


def test_put_away_moves_the_newest_of_that_title(api, capsys, monkeypatch):
    monkeypatch.setattr(
        "builtins.input", lambda *a: pytest.fail("must not ask with --yes")
    )
    assert cli.main(["put-away", "docs", "--yes"]) == 0
    assert api == ["/api/kept-work/h1/put-away"]
    out = capsys.readouterr().out
    assert "put away docs: its folder is in Left over (`mindflock leftovers`)" in out
    assert "`mindflock reopen docs` brings it all back" in out


def test_put_away_asks_on_a_terminal(api, capsys, monkeypatch):
    seen = {}
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda p: seen.setdefault("p", p) and "n")
    assert cli.main(["put-away", "docs"]) == 0
    assert api == [] and "Nothing moved." in capsys.readouterr().out
    assert (
        "moves whole to Left over" in seen["p"]
        and "Reopen brings it all back" in seen["p"]
    )
    assert seen["p"].endswith("[y/N] ")


def test_put_away_without_a_terminal_needs_yes(api, capsys, monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.main(["put-away", "docs"]) == 1
    assert api == [] and "add --yes" in capsys.readouterr().out


@pytest.mark.parametrize(
    "title, where",
    [
        ("deleted", "in Left over"),
        ("put-away-held", "in Left over"),
        ("trashed", "in the Trash"),
        ("gone-one", "gone"),
    ],
)
def test_put_away_of_a_folder_already_away_moves_nothing(api, capsys, title, where):
    assert cli.main(["put-away", title, "--yes"]) == 0
    assert api == []
    assert (
        "Nothing moved: the folder of %s is %s." % (title, where)
        in capsys.readouterr().out
    )


def test_put_away_refuses_an_in_place_session_and_an_unknown_title(api, capsys):
    assert cli.main(["put-away", "mine", "--yes"]) == 1
    assert "in place" in capsys.readouterr().err
    assert cli.main(["put-away", "nope", "--yes"]) == 1
    assert "nothing called 'nope' in Recently closed" in capsys.readouterr().err
    assert api == []


def test_put_away_says_why_the_server_kept_it(api, capsys, monkeypatch):
    def refuse(base, path, payload=None, timeout=None):
        raise client.ApiError(409, "a session still works in it", {})

    monkeypatch.setattr(client, "post", refuse)
    assert cli.main(["put-away", "docs", "--yes"]) == 1
    assert (
        "could not put docs away: a session still works in it"
        in capsys.readouterr().err
    )


def test_help_lists_them_with_the_session_commands():
    text = cli._build_parser().format_help()
    sessions = text.split("Sessions:")[1].split("This computer:")[0]
    for name in ("recent", "reopen", "put-away"):
        assert "\n  " + name + " " in sessions
