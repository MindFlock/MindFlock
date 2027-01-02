"""Forget means gone: a folder MindFlock moved to the Trash, once the Trash
is emptied, leaves nothing behind and asks the person for nothing.

A disk walk in a preview (one working day: 8 sessions, one deleted and its
folder moved to the Trash, one put away, the Trash emptied, Forget pressed
on both) found, for each folder gone for good:

* a "No longer in the Trash" row asking the person to press Forget it for a
  Trash they had emptied themselves;
* git's worktree note, unlocked but kept (``git worktree list``:
  "prunable") until git's own prune, three months on;
* the line of ``worktrees_created.jsonl`` saying MindFlock made it, which
  nothing ever dropped (the worktree collector drops a line only for a
  folder it removes itself): one more line per deleted session, for ever.

The owner's rules (2027-01-02): an emptied Trash is forgotten by itself, with
one line in removals.log and no row; Forget removes git's ONE note for that
folder (never a blanket prune); anything MindFlock can't read keeps it all.
The creation line stays while its branch is still in the repository: it is
the proof that branch is MindFlock's (``branch_tidy``).
"""

from __future__ import annotations

import os
import stat

import pytest

from backend.session.git import created
from backend.web.core import holding
from tests.unit.test_finished_tidy import commit, env, git  # noqa: F401


def _trashed(env, name, branch):
    """A worktree MindFlock made, put in Left over and moved to the Trash →
    its record (state "trashed", with its ``trash_path``)."""
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path)
    commit(path, "a.txt", "work\n")
    created.record_created(path, env["repo"], branch, title=name)
    rec, err = holding.put(path, "a test's Delete", repo=env["repo"], title=name)
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    rec = holding._read_file(os.path.join(holding.root(), rec["id"], holding.RECORD))
    assert rec["state"] == "trashed" and rec["trash_path"]
    return rec


def _empty_the_trash(env, rec):
    os.rename(rec["trash_path"], os.path.join(str(env["tmp"]), "emptied-" + rec["id"]))


def _record_there(rec):
    return os.path.isdir(os.path.join(holding.root(), rec["id"]))


def _lines():
    return set(created.load_records())


def _notes(env):
    """git's worktree notes of the repository: {path: porcelain lines}."""
    out = git(env["repo"], "worktree", "list", "--porcelain")
    notes = {}
    for block in out.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and lines[0].startswith("worktree "):
            notes[os.path.realpath(lines[0][len("worktree ") :])] = lines[1:]
    return notes


def _removals_log(env):
    p = os.path.join(str(env["home"]), "logs", "removals.log")
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def test_an_emptied_trash_is_forgotten_by_itself_with_no_row(env):
    rec = _trashed(env, "w-deleted", "u/w-deleted")
    head = git(rec["trash_path"], "rev-parse", "HEAD")
    git(env["repo"], "branch", "-D", "u/w-deleted")  # Delete takes the branch
    held_at = os.path.realpath(rec["folder"])
    assert held_at in _notes(env)  # git's note, locked, for Put back
    _empty_the_trash(env, rec)

    s = holding.summary()

    assert s["lost"] == [] and s["items"] == []  # no row, nothing to press
    assert not _record_there(rec)
    assert held_at not in _notes(env)  # git's ONE note is gone, not "prunable"
    assert created._norm(rec["path"]) not in _lines()
    # Its commit is still kept (pinned, listed under Commits kept).
    assert head in [p["sha"] for p in holding.kept_pins()]
    log = _removals_log(env)
    assert "forget " in log and "the Trash was emptied" in log


def test_the_creation_line_stays_while_its_branch_is_there(env):
    rec = _trashed(env, "w-put-away", "u/w-put-away")
    _empty_the_trash(env, rec)
    holding.summary()
    assert not _record_there(rec)
    line = created.load_records().get(created._norm(rec["path"]))
    assert line and line["branch"] == "u/w-put-away"


def test_the_creation_line_stays_when_the_repository_cannot_be_read(env, tmp_path):
    rec = _trashed(env, "w-unmounted", "u/w-unmounted")
    git(env["repo"], "branch", "-D", "u/w-unmounted")
    _empty_the_trash(env, rec)
    moved = str(tmp_path / "drive-not-mounted")
    os.rename(env["repo"], moved)  # the drive it is on, unplugged
    try:
        holding.summary()
        assert created._norm(rec["path"]) in _lines()
    finally:
        os.rename(moved, env["repo"])


def test_forget_takes_only_its_own_note_and_line(env):
    # Another tool's worktree whose folder is gone: git lists it
    # "prunable". MindFlock's Forget never runs a blanket prune.
    other = os.path.join(str(env["tmp"]), "someone-elses")
    git(env["repo"], "worktree", "add", "-q", "--detach", other)
    os.rename(other, other + "-moved")
    keep = os.path.join(env["root"], "w-live")
    git(env["repo"], "worktree", "add", "-q", "-b", "u/w-live", keep)
    created.record_created(keep, env["repo"], "u/w-live", title="w-live")
    rec = _trashed(env, "w-gone", "u/w-gone")
    git(env["repo"], "branch", "-D", "u/w-gone")
    _empty_the_trash(env, rec)

    holding.summary()

    notes = _notes(env)
    assert os.path.realpath(other) in notes  # still there, prunable
    assert os.path.realpath(keep) in notes
    assert os.path.realpath(rec["folder"]) not in notes
    assert _lines() == {created._norm(keep)}


def test_a_folder_still_in_the_trash_is_never_forgotten(env):
    rec = _trashed(env, "w-in-trash", "u/w-in-trash")
    s = holding.summary()
    assert s["lost"] == [] and _record_there(rec)
    assert os.path.realpath(rec["folder"]) in _notes(env)


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="POSIX, not root")
def test_a_trash_that_cannot_be_read_keeps_it_all_with_no_row(env):
    rec = _trashed(env, "w-unreadable", "u/w-unreadable")
    _empty_the_trash(env, rec)
    trash = os.path.dirname(rec["trash_path"])
    mode = os.stat(trash).st_mode
    os.chmod(trash, 0)  # no permission to read the Trash
    try:
        s = holding.summary()
    finally:
        os.chmod(trash, stat.S_IMODE(mode))
    assert s["lost"] == []  # no row either
    assert _record_there(rec)  # unsure: nothing goes
    assert os.path.realpath(rec["folder"]) in _notes(env)
    assert created._norm(rec["path"]) in _lines()


def test_a_recycle_bin_with_no_path_keeps_it_all_with_no_row(env):
    rec = _trashed(env, "w-bin", "u/w-bin")
    rd = os.path.join(holding.root(), rec["id"])
    holding._write(rd, dict(rec, trash_path="", trash_name="Recycle Bin"))
    _empty_the_trash(env, rec)
    s = holding.summary()
    assert s["lost"] == [] and _record_there(rec)
    assert os.path.realpath(rec["folder"]) in _notes(env)
