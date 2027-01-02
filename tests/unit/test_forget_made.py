"""Forget it takes MindFlock's "I made this worktree" line with the folder.

A disk walk in a preview (one working day: 8 sessions, one deleted and its
folder moved to the Trash, one put away, the Trash emptied, Forget pressed
on both) found ``worktrees_created.jsonl`` still holding a line for each
folder gone for good: nothing ever dropped it (the worktree collector drops
a line only for a folder it removes itself), so it grew by one line per
deleted session for ever. The line stays while its branch is still in the
repository: it is the proof that branch is MindFlock's (``branch_tidy``).
"""

from __future__ import annotations

import os

from backend.session.git import created
from backend.web.core import holding
from tests.unit.test_finished_tidy import commit, env, git  # noqa: F401


def _lost(env, name, branch):
    """A worktree MindFlock made, put in Left over, moved to the Trash, the
    Trash emptied: a "No longer in the Trash" row → (record, row)."""
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path)
    commit(path, "a.txt", "work\n")
    created.record_created(path, env["repo"], branch, title=name)
    rec, err = holding.put(path, "a test's Delete", repo=env["repo"], title=name)
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    rec = holding._read_file(os.path.join(holding.root(), rec["id"], holding.RECORD))
    os.rename(rec["trash_path"], os.path.join(str(env["tmp"]), "emptied-" + name))
    rows = [r for r in holding.summary()["lost"] if r["id"] == rec["id"]]
    assert rows
    return rec, rows[0]


def _lines():
    return set(created.load_records())


def test_forget_drops_the_line_of_a_folder_whose_branch_is_gone(env):
    rec, row = _lost(env, "w-deleted", "u/w-deleted")
    git(env["repo"], "branch", "-D", "u/w-deleted")  # Delete takes the branch
    assert created._norm(rec["path"]) in _lines()
    assert holding.forget(rec["id"], row["name"]) == ""
    assert created._norm(rec["path"]) not in _lines()


def test_forget_keeps_the_line_while_its_branch_is_there(env):
    rec, row = _lost(env, "w-put-away", "u/w-put-away")
    assert holding.forget(rec["id"], row["name"]) == ""
    line = created.load_records().get(created._norm(rec["path"]))
    assert line and line["branch"] == "u/w-put-away"


def test_forget_keeps_the_line_when_the_repository_cannot_be_read(env, tmp_path):
    rec, row = _lost(env, "w-unmounted", "u/w-unmounted")
    git(env["repo"], "branch", "-D", "u/w-unmounted")
    moved = str(tmp_path / "drive-not-mounted")
    os.rename(env["repo"], moved)  # the drive it is on, unplugged
    try:
        assert holding.forget(rec["id"], row["name"]) == ""
        assert created._norm(rec["path"]) in _lines()
    finally:
        os.rename(moved, env["repo"])


def test_forget_leaves_every_other_line(env):
    keep = os.path.join(env["root"], "w-live")
    git(env["repo"], "worktree", "add", "-q", "-b", "u/w-live", keep)
    created.record_created(keep, env["repo"], "u/w-live", title="w-live")
    rec, row = _lost(env, "w-gone", "u/w-gone")
    git(env["repo"], "branch", "-D", "u/w-gone")
    assert holding.forget(rec["id"], row["name"]) == ""
    assert _lines() == {created._norm(keep)}
