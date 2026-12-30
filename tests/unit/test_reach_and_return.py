"""Reach and return: leaving MindFlock for another tool lands at the exact
place in one click, and what happened there comes back to the session.

* the editor opens the file at the line, in each editor's own spelling
  (core.ide_launch.goto_tail), through ``POST /ide {path, line}``, and never
  a file outside the worktree;
* each unresolved review thread on the checks strip carries its file, line
  and page (core.pr_checks.thread_rows);
* a session started from a ticket links to it, and the ticket's state on
  the board comes back to the row (core.session_tickets).
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from types import SimpleNamespace

import pytest

from backend.web import server
from backend.web.core import ide_launch as L
from backend.web.core import pr_checks
from backend.web.core import session_tickets as st


# --------------------------------------------------------------------------- #
# The editor, at the file and line
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "cmd, want",
    [
        ("cursor", ["/w", "-g", "/w/a.py:12"]),
        ("code", ["/w", "-g", "/w/a.py:12"]),
        ("codium", ["/w", "-g", "/w/a.py:12"]),
        ("windsurf", ["/w", "-g", "/w/a.py:12"]),
        ("/usr/local/bin/code-insiders", ["/w", "-g", "/w/a.py:12"]),
        ("zed", ["/w", "/w/a.py:12"]),
        ("subl", ["/w", "/w/a.py:12"]),
        ("pycharm", ["/w", "--line", "12", "/w/a.py"]),
        ("idea", ["/w", "--line", "12", "/w/a.py"]),
        ("nvim", ["+12", "/w/a.py"]),
        ("vim", ["+12", "/w/a.py"]),
        ("emacs", ["+12", "/w/a.py"]),
        ("hx", ["/w/a.py:12"]),
        ("my-own-editor", ["/w/a.py"]),
    ],
)
def test_each_editor_opens_the_file_at_the_line(cmd, want):
    assert L.goto_tail(cmd, "/w", ("/w/a.py", 12)) == want


def test_no_file_opens_the_folder_as_before():
    assert L.goto_tail("cursor", "/w") == ["/w"]


def test_macos_without_the_shell_command_uses_the_editor_url():
    assert L._url_for("cursor", ("/w/a b.py", 3)) == "cursor://file/w/a%20b.py:3"
    assert L._url_for("code", ("/w/x.py", 1)) == "vscode://file/w/x.py:1"
    assert L._url_for("zed", ("/w/x.py", 1)) is None


def test_launch_passes_the_line_to_a_gui_editor(monkeypatch):
    seen = []
    monkeypatch.setattr(L, "_popen_detached", lambda argv, env=None: seen.append(argv))
    monkeypatch.setattr(L.shutil, "which", lambda b: "/bin/" + b)
    monkeypatch.setattr(L.osenv, "os_kind", lambda: "linux")
    L.launch_ide("/x/ws", argv=["code"], goto=("/x/ws/src/a.py", 40))
    assert seen == [["code", "/x/ws", "-g", "/x/ws/src/a.py:40"]]


class _Inst:
    def __init__(self, wt):
        self.wt = str(wt)
        self.Title = "rr-sess"

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self.wt


@pytest.fixture
def sess(tmp_path, monkeypatch):
    wt = tmp_path / "repo"
    (wt / "src").mkdir(parents=True)
    (wt / "src" / "a.py").write_text("x = 1\n")
    (tmp_path / "secret.txt").write_text("no\n")
    monkeypatch.setitem(server.ENGINE.instances, "rr-sess", _Inst(wt))
    monkeypatch.setattr(server, "_cursor_windows_open", lambda wt: True)
    monkeypatch.setattr(server, "_focus_cursor_window", lambda wt: None)
    calls = []
    monkeypatch.setattr(L, "launch_ide", lambda *a, **k: calls.append(a))
    return wt, calls


def test_ide_route_opens_a_worktree_file_at_its_line(sess):
    from fastapi.testclient import TestClient

    wt, calls = sess
    c = TestClient(server.app)
    r = c.post("/api/instances/rr-sess/ide", json={"path": "src/a.py", "line": 7})
    assert r.status_code == 200, r.text
    assert calls[-1] == (str(wt), None, (os.path.join(str(wt), "src", "a.py"), 7))
    r = c.post("/api/instances/rr-sess/ide")  # no body: the folder, as before
    assert r.status_code == 200 and calls[-1] == (str(wt),)


@pytest.mark.parametrize(
    "bad", ["../secret.txt", "/etc/hosts", ".git/config", "nope.py"]
)
def test_ide_route_refuses_a_file_outside_the_worktree(sess, bad):
    from fastapi.testclient import TestClient

    _wt, calls = sess
    r = TestClient(server.app).post(
        "/api/instances/rr-sess/ide", json={"path": bad, "line": 1}
    )
    assert r.status_code == 400 and not calls


# --------------------------------------------------------------------------- #
# Review threads: file, line, page
# --------------------------------------------------------------------------- #
def test_thread_rows_carry_where_and_who():
    rows = pr_checks.thread_rows(
        [
            {
                "path": "src/a.py",
                "line": 12,
                "url": "https://example.test/pr/1#r1",
                "comments": [
                    {"author": "rev", "body": "Please  keep\nthe guard", "url": "u"}
                ],
            },
            {
                "path": "",
                "line": None,
                "url": "",
                "comments": [
                    {"author": "", "body": "x" * 400, "url": "https://example.test/c"}
                ],
            },
        ]
        + [
            {"path": "f%d" % i, "line": i + 1, "url": "", "comments": []}
            for i in range(9)
        ]
    )
    assert rows[0] == {
        "path": "src/a.py",
        "line": 12,
        "url": "https://example.test/pr/1#r1",
        "author": "rev",
        "text": "Please keep the guard",
    }
    assert rows[1]["url"] == "https://example.test/c" and rows[1]["text"].endswith("…")
    assert rows[1]["line"] is None
    assert len(rows) == pr_checks.THREADS_SHOWN


# --------------------------------------------------------------------------- #
# The ticket a session came from
# --------------------------------------------------------------------------- #
def _story(state="To do"):
    return SimpleNamespace(
        id="123",
        slug="sc-123",
        name="Fix the login loop",
        app_url="https://tracker.test/story/123",
        state=state,
    )


def test_a_started_ticket_is_on_the_row_with_its_link():
    st.remember("tix-sess", "shortcut", _story(), now=1000.0)
    row = st.row_field("tix-sess")
    assert row == {
        "source": "shortcut",
        "id": "123",
        "key": "sc-123",
        "name": "Fix the login loop",
        "url": "https://tracker.test/story/123",
        "state": "To do",
        "moved_at": 0.0,
    }
    assert st.row_field("other") is None


def test_a_ticket_moved_on_the_board_comes_back_to_the_row():
    st.remember("tix-sess", "shortcut", _story(), now=1000.0)
    asked = []

    async def fetch(source, ticket_id):
        asked.append((source, ticket_id))
        return _story("In review")

    # Not due yet: nothing is asked.
    assert asyncio.run(st.refresh(["tix-sess"], fetch, now=1000.0 + 10)) == []
    assert asked == []
    later = 1000.0 + st.CHECK_EVERY_S + 1
    assert asyncio.run(st.refresh(["tix-sess"], fetch, now=later)) == ["tix-sess"]
    assert asked == [("shortcut", "123")]
    row = st.row_field("tix-sess")
    assert row["state"] == "In review" and row["moved_at"] == later


def test_a_tracker_that_cannot_answer_leaves_the_state():
    st.remember("tix-sess", "jira", _story("To do"), now=0.0)

    async def broken(source, ticket_id):
        raise RuntimeError("offline")

    assert asyncio.run(st.refresh(["tix-sess"], broken, now=st.CHECK_EVERY_S + 5)) == []
    assert st.row_field("tix-sess")["state"] == "To do"
    # …and is asked again only after another wait.
    assert st.due(["tix-sess"], now=st.CHECK_EVERY_S + 10) == []


def test_after_the_start_move_it_is_asked_again_soon():
    st.remember("tix-sess", "linear", _story(), now=5000.0)
    assert st.due(["tix-sess"], now=5001.0) == []
    st.recheck("tix-sess")
    assert st.due(["tix-sess"], now=5001.0) == ["tix-sess"]


def test_the_row_builder_reads_it(monkeypatch):
    st.remember("tix-sess", "shortcut", _story(), now=1.0)
    src = open(server.__file__, encoding="utf-8").read()
    assert src.count('d["ticket"] = _session_tickets.row_field(') == 3
