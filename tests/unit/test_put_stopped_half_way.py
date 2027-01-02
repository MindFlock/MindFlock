"""A Put stopped right after its rename is finished at the next look.

A disk walk in a preview stopped the server (a restart is an execv: every
thread stops where it is) in the middle of a Delete and of a Put away, just
after the folder arrived in the holding folder. The record stayed "moving"
for ever, and git's note of the worktree still named its old path, unlocked:
``git worktree list`` called it "prunable", so the person's own ``git
worktree prune`` or gc would take it and the held folder would be no
checkout any more. The next look (``summary`` → ``clear_stuck``) now runs
Put's remaining steps: git told where it is, its HEAD pinned and detached,
its note locked, the record "held".
"""

from __future__ import annotations

import os

from backend.web.core import holding
from tests.unit.test_finished_tidy import commit, env, git  # noqa: F401


def _stopped_put(env, monkeypatch, name):
    """Put a worktree, stopped just after its rename → its record."""
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", "u/" + name, path)
    commit(path, "a.txt", "work\n")
    real = holding._settle
    holding._settle = lambda rec, *a, **k: (rec, "")  # the stop
    try:
        rec, err = holding.put(path, "t", repo=env["repo"], kind="deleted")
    finally:
        holding._settle = real
    assert rec and not err, err
    on_disk = holding._read_file(
        os.path.join(holding.root(), rec["id"], holding.RECORD)
    )
    assert on_disk["state"] == "moving" and os.path.isdir(rec["folder"])
    assert not os.path.exists(path)
    return rec


def _note(env, path):
    """git's porcelain lines for the worktree at ``path`` (None: no note)."""
    out = git(env["repo"], "worktree", "list", "--porcelain")
    for block in out.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and os.path.realpath(lines[0][len("worktree ") :]) == os.path.realpath(
            path
        ):
            return lines[1:]
    return None


def test_the_half_way_state_is_what_the_walk_found(env, monkeypatch):
    rec = _stopped_put(env, monkeypatch, "w-half")
    old = _note(env, rec["path"])
    assert old and any(ln.startswith("prunable") for ln in old)
    assert _note(env, rec["folder"]) is None


def test_the_next_look_finishes_it(env, monkeypatch):
    rec = _stopped_put(env, monkeypatch, "w-finish")
    head = git(rec["folder"], "rev-parse", "HEAD")

    s = holding.summary()

    on_disk = holding._read_file(
        os.path.join(holding.root(), rec["id"], holding.RECORD)
    )
    assert on_disk["state"] == "held"
    assert rec["id"] in [i["id"] for i in s["items"]]
    assert _note(env, rec["path"]) is None  # no note at the old path
    lines = _note(env, rec["folder"])
    assert lines is not None and any(ln.startswith("locked") for ln in lines)
    assert not any(ln.startswith("prunable") for ln in lines)
    # Its commit is pinned and its branch free, as a whole Put leaves it.
    assert git(env["repo"], "rev-parse", on_disk["pin"]) == head
    assert on_disk["detached_from"] == "u/w-finish"
    assert git(rec["folder"], "status", "--porcelain") == ""


def test_put_back_works_after_it_is_finished(env, monkeypatch):
    rec = _stopped_put(env, monkeypatch, "w-back")
    holding.summary()
    where, note = holding.put_back(rec["id"])
    assert where == rec["path"] and note == "On its branch u/w-back again."
    assert os.path.isdir(rec["path"])
    assert git(rec["path"], "rev-parse", "--abbrev-ref", "HEAD") == "u/w-back"


def test_something_at_its_path_again_leaves_it_as_it_is(env, monkeypatch):
    rec = _stopped_put(env, monkeypatch, "w-other")
    os.makedirs(rec["path"])  # something else stands there now
    holding.summary()
    on_disk = holding._read_file(
        os.path.join(holding.root(), rec["id"], holding.RECORD)
    )
    assert on_disk["state"] == "moving"
