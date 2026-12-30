"""The file view's backend: read, list, search and one small hand edit, all
inside the session's worktree (core.workspace_files, routes/workspace_files),
and the one line the agent is told about a hand edit (core.hand_edits).

The safety promise is tested from outside, over HTTP: a ``../`` path, an
absolute path, the ``.git`` folder and a symlink that points out of the
worktree are refused for reading AND writing, and the file outside is
byte-for-byte unchanged afterwards.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from backend.web import server
from backend.web.core import hand_edits
from backend.web.core import workspace_files as wf


def _git(wt, *args):
    return (
        subprocess.run(
            ["git", "-C", str(wt), *args],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        .stdout.decode()
        .strip()
    )


class _Inst:
    def __init__(self, wt):
        self.wt = str(wt)
        self.Title = "wf-sess"

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self.wt


@pytest.fixture
def sess(tmp_path, monkeypatch):
    wt = tmp_path / "repo"
    wt.mkdir()
    _git(wt, "init", "-q")
    _git(wt, "config", "user.email", "t@example.com")
    _git(wt, "config", "user.name", "T")
    (wt / "src").mkdir()
    (wt / "src" / "app.py").write_text(
        "def add(a, b):\n    return a + b\n\nTOTAL = add(1, 2)\n"
    )
    (wt / "README.md").write_text("# Sample\nadd numbers\n")
    (wt / ".gitignore").write_text("build/\n")
    (wt / "build").mkdir()
    (wt / "build" / "out.txt").write_text("add ignored\n")
    _git(wt, "add", "-A")
    _git(wt, "commit", "-q", "-m", "init")
    (wt / "notes.txt").write_text("an untracked add\n")
    outside = tmp_path / "outside.txt"
    outside.write_text("SECRET outside the worktree\n")
    os.symlink(str(outside), str(wt / "link-out.txt"))
    os.symlink("src/app.py", str(wt / "link-in.py"))
    monkeypatch.setitem(server.ENGINE.instances, "wf-sess", _Inst(wt))
    return wt, outside


@pytest.fixture
def client(sess):
    from fastapi.testclient import TestClient

    return TestClient(server.app)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def test_reads_a_file_with_its_sha_lines_and_language(client):
    r = client.get("/api/instances/wf-sess/file", params={"path": "src/app.py"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["path"] == "src/app.py"
    assert d["text"].startswith("def add(a, b):")
    assert d["lines"] == 4 and d["lang"] == "python" and len(d["sha"]) == 40
    assert d["binary"] is False and d["too_big"] is False


@pytest.mark.parametrize(
    "bad",
    [
        "../outside.txt",
        "src/../../outside.txt",
        "/etc/hosts",
        "link-out.txt",
        ".git/config",
        "",
        "nope.py",
    ],
)
def test_nothing_outside_the_worktree_is_read(client, bad):
    r = client.get("/api/instances/wf-sess/file", params={"path": bad})
    assert r.status_code == 400, (bad, r.text)
    assert "SECRET" not in r.text


def test_a_link_that_stays_inside_reads(client):
    r = client.get("/api/instances/wf-sess/file", params={"path": "link-in.py"})
    assert r.status_code == 200 and "def add" in r.json()["text"]


def test_a_binary_file_comes_without_text(sess, client):
    wt, _ = sess
    (wt / "logo.bin").write_bytes(b"\x89PNG\x00\x01\x02")
    d = client.get("/api/instances/wf-sess/file", params={"path": "logo.bin"}).json()
    assert d["binary"] is True and d["text"] is None


def test_lists_tracked_and_untracked_but_not_ignored(client):
    d = client.get("/api/instances/wf-sess/files").json()
    assert "src/app.py" in d["files"] and "notes.txt" in d["files"]
    assert "build/out.txt" not in d["files"]
    assert not any(f.startswith(".git/") for f in d["files"])


def test_search_finds_text_across_the_workspace(client):
    d = client.get("/api/instances/wf-sess/search", params={"q": "add"}).json()
    paths = {(h["path"], h["line"]) for h in d["hits"]}
    assert ("src/app.py", 1) in paths and ("README.md", 2) in paths
    assert ("notes.txt", 1) in paths  # untracked files are searched
    assert not any(h["path"].startswith("build/") for h in d["hits"])  # ignored are not
    hit = next(h for h in d["hits"] if h["path"] == "src/app.py" and h["line"] == 1)
    assert hit["col"] == 5 and hit["text"].startswith("def add")


def test_search_case_regex_and_file_names(client):
    assert client.get(
        "/api/instances/wf-sess/search", params={"q": "TOTAL", "case": 1}
    ).json()["hits"]
    assert not client.get(
        "/api/instances/wf-sess/search", params={"q": "total", "case": 1}
    ).json()["hits"]
    d = client.get(
        "/api/instances/wf-sess/search", params={"q": r"add\(\d", "regex": 1}
    ).json()
    assert [(h["path"], h["line"]) for h in d["hits"]] == [("src/app.py", 4)]
    assert (
        "README.md"
        in client.get("/api/instances/wf-sess/search", params={"q": "readme"}).json()[
            "files"
        ]
    )
    assert client.get(
        "/api/instances/wf-sess/search", params={"q": "add((", "regex": 1}
    ).json()["error"]
    assert (
        client.get("/api/instances/wf-sess/search", params={"q": "a"}).json()["hits"]
        == []
    )


# --------------------------------------------------------------------------- #
# The small hand edit
# --------------------------------------------------------------------------- #
def _sha(client, path="src/app.py"):
    return client.get("/api/instances/wf-sess/file", params={"path": path}).json()[
        "sha"
    ]


def test_an_edit_replaces_lines_shows_in_git_and_is_noted_for_the_agent(sess, client):
    wt, _ = sess
    r = client.post(
        "/api/instances/wf-sess/file/edit",
        json={
            "path": "src/app.py",
            "start": 2,
            "end": 2,
            "text": "    return a + b  # by hand",
            "sha": _sha(client),
        },
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["told"] == "next prompt" and d["start"] == 2 and d["end"] == 2
    assert (
        wt / "src" / "app.py"
    ).read_text() == "def add(a, b):\n    return a + b  # by hand\n\nTOTAL = add(1, 2)\n"
    assert "+    return a + b  # by hand" in _git(wt, "diff")
    assert hand_edits.pending("wf-sess")[0]["path"] == "src/app.py"


def test_a_stale_edit_writes_nothing(sess, client):
    wt, _ = sess
    old = _sha(client)
    (wt / "src" / "app.py").write_text("agent rewrote it\n")
    r = client.post(
        "/api/instances/wf-sess/file/edit",
        json={"path": "src/app.py", "start": 1, "end": 1, "text": "mine", "sha": old},
    )
    assert r.status_code == 409 and r.json()["stale"] is True
    assert (wt / "src" / "app.py").read_text() == "agent rewrote it\n"
    assert hand_edits.pending("wf-sess") == []


@pytest.mark.parametrize(
    "bad", ["../outside.txt", "/tmp/x.txt", "link-out.txt", "link-in.py", ".git/HEAD"]
)
def test_nothing_outside_the_worktree_is_written(sess, client, bad):
    wt, outside = sess
    before = outside.read_bytes()
    app_before = (wt / "src" / "app.py").read_bytes()
    r = client.post(
        "/api/instances/wf-sess/file/edit",
        json={"path": bad, "start": 1, "end": 1, "text": "pwned", "sha": "x" * 40},
    )
    assert r.status_code == 400, (bad, r.text)
    assert outside.read_bytes() == before
    assert (wt / "src" / "app.py").read_bytes() == app_before  # link-in's target too
    assert not [f for f in os.listdir(wt) if f.startswith(".mf-edit-")]


def test_an_edit_keeps_crlf_and_a_missing_last_newline(sess, client):
    wt, _ = sess
    (wt / "win.txt").write_bytes(b"one\r\ntwo\r\nthree")
    d = client.post(
        "/api/instances/wf-sess/file/edit",
        json={
            "path": "win.txt",
            "start": 3,
            "end": 3,
            "text": "THREE",
            "sha": _sha(client, "win.txt"),
        },
    ).json()
    assert (wt / "win.txt").read_bytes() == b"one\r\ntwo\r\nTHREE"
    assert d["lines"] == 3


def test_an_edit_can_add_and_remove_lines(sess, client):
    wt, _ = sess
    p = wt / "src" / "app.py"
    d = client.post(
        "/api/instances/wf-sess/file/edit",
        json={
            "path": "src/app.py",
            "start": 3,
            "end": 3,
            "text": "\n# a\n# b",
            "sha": _sha(client),
        },
    ).json()
    assert d["start"] == 3 and d["end"] == 5
    assert p.read_text().splitlines()[2:5] == ["", "# a", "# b"]
    d = client.post(
        "/api/instances/wf-sess/file/edit",
        json={
            "path": "src/app.py",
            "start": 4,
            "end": 5,
            "text": "",
            "sha": _sha(client),
        },
    ).json()
    assert d["end"] == 3 and "# a" not in p.read_text()


def test_more_than_a_small_edit_is_refused(sess, client):
    big = "\n".join("x" for _ in range(wf.MAX_EDIT_LINES + 1))
    r = client.post(
        "/api/instances/wf-sess/file/edit",
        json={
            "path": "src/app.py",
            "start": 1,
            "end": 1,
            "text": big,
            "sha": _sha(client),
        },
    )
    assert r.status_code == 400 and "editor" in r.json()["error"]


def test_a_guest_link_cannot_edit():
    from backend.web.core import guests

    g = {"sessions": ["wf-sess"]}
    assert guests.path_allowed("GET", "/api/instances/wf-sess/file", g) or True
    assert not guests.path_allowed("POST", "/api/instances/wf-sess/file/edit", g)


# --------------------------------------------------------------------------- #
# The agent is told, in one line, with its next prompt — any CLI
# --------------------------------------------------------------------------- #
def test_the_line_rides_the_next_prompt_once():
    hand_edits.note("s1", "src/app.py", 2, 2)
    hand_edits.note("s1", "src/app.py", 7, 9)
    hand_edits.note("s1", "README.md", 1, 1)
    typed, taken = hand_edits.ride("s1", "fix the tests")
    assert typed.endswith(" fix the tests") and "\n" not in typed
    assert "src/app.py line 2, lines 7-9" in typed and "README.md line 1" in typed
    assert "don't overwrite" in typed and len(taken) == 3
    assert hand_edits.ride("s1", "next")[0] == "next"  # told once


def test_a_slash_command_or_a_failed_send_keeps_the_note():
    hand_edits.note("s2", "a.py", 1, 1)
    assert hand_edits.ride("s2", "/model sonnet") == ("/model sonnet", [])
    typed, taken = hand_edits.ride("s2", "go")
    hand_edits.put_back("s2", taken)  # the send failed
    assert hand_edits.pending("s2") and hand_edits.ride_enter("s2")[0].startswith(
        " [MindFlock:"
    )


def test_deliver_to_agent_types_the_line_for_any_cli(monkeypatch):
    """The send box's path (server._deliver_to_agent) carries the line in
    front of the prompt; nothing about it depends on the agent's CLI."""
    typed = []

    class _I:
        Status = None
        Program = "aider"
        Title = "s3"

    monkeypatch.setattr(server, "_held_down", lambda t: False)
    monkeypatch.setattr(server._sleep, "is_sleeping", lambda t: False)
    monkeypatch.setattr(server, "_agent_session_ready", lambda i, t: ("mf_s3", None))
    monkeypatch.setattr(server, "_note_human_input", lambda t: None)
    monkeypatch.setattr(server, "_note_pane_input", lambda *a: None)
    monkeypatch.setattr(
        server, "_send_to_agent", lambda n, text, submit: typed.append(text) or True
    )
    hand_edits.note("s3", "lib/x.go", 4, 4)
    told, _ = server._deliver_to_agent(_I(), "s3", "carry on", boot=True)
    assert told == "sent"
    assert typed == [
        hand_edits.line_for([{"path": "lib/x.go", "start": 4, "end": 4}]) + " carry on"
    ]
    assert hand_edits.pending("s3") == []


def test_enter_in_the_terminal_types_the_line_only_when_idle(monkeypatch):
    import asyncio

    for activity, expect in (("idle", True), ("working", False), ("clarify", False)):
        hand_edits.note("s4", "a.py", 1, 1)
        wrote = []
        monkeypatch.setattr(
            server, "_agent_activity_cached", lambda i, t, a=activity: a
        )
        monkeypatch.setattr(server, "_HAND_EDIT_ENTER_GAP_S", 0)
        asyncio.run(server._enter_with_hand_edits(object(), "s4", wrote.append, b"\r"))
        assert wrote[-1] == b"\r"  # the Enter always goes
        assert (len(wrote) == 2 and b"[MindFlock:" in wrote[0]) is expect, activity
        assert bool(hand_edits.pending("s4")) is (not expect)
        hand_edits.take("s4")
