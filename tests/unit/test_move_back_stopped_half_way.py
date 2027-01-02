"""A Put back, a Reopen or a Move to Trash stopped after its rename is
finished at the next look.

A disk walk in a preview stopped the server in the middle of each move out
of the holding folder. A Put back (and the Reopen of a put-away session,
which puts it back first) stopped after its rename left the folder at its
path with HEAD detached. git's note still named the held folder and stayed
locked, and the "held" record stayed for ever with no row to press. A Move
to Trash stopped after its rename was written "trashed" with no
``trash_path`` even while its folder sat in the Trash, so emptying the Trash
later never forgot it: its record and git's locked note stayed for ever.
The next look (``summary`` → ``clear_stuck``) now finishes the one and
finds the other in the Trash.
"""

from __future__ import annotations

import os
import shutil

from backend.web.core import holding
from tests.unit.test_finished_tidy import commit, env, git  # noqa: F401


def _held(env, name):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", "u/" + name, path)
    commit(path, "a.txt", "work\n")
    rec, err = holding.put(path, "t", repo=env["repo"], kind="deleted")
    assert rec and not err, err
    return rec


def _record(rec):
    return holding._read_file(os.path.join(holding.root(), rec["id"], holding.RECORD))


def _note(env, path):
    out = git(env["repo"], "worktree", "list", "--porcelain")
    for block in out.split("\n\n"):
        lines = block.strip().splitlines()
        if lines and os.path.realpath(lines[0][len("worktree ") :]) == os.path.realpath(
            path
        ):
            return lines[1:]
    return None


# --------------------------------------------------------------------------- #
# Put back (and Reopen, which puts it back first)
# --------------------------------------------------------------------------- #
def _stopped_put_back(env, name):
    """A held worktree whose Put back stopped right after its one rename."""
    rec = _held(env, name)
    os.rename(rec["folder"], rec["path"])
    assert _record(rec)["state"] == "held"
    return rec


def test_the_half_way_put_back_is_what_the_walk_found(env):
    rec = _stopped_put_back(env, "b-half")
    assert git(rec["path"], "rev-parse", "--abbrev-ref", "HEAD") == "HEAD"
    assert _note(env, rec["path"]) is None  # git still names the held folder
    assert any(ln.startswith("locked") for ln in _note(env, rec["folder"]))


def test_the_next_look_finishes_the_put_back(env):
    rec = _stopped_put_back(env, "b-finish")
    holding.summary()
    assert holding.read(rec["id"]) is None  # the record is gone
    assert not os.path.exists(os.path.join(holding.root(), rec["id"]))
    lines = _note(env, rec["path"])
    assert lines is not None and not any(ln.startswith("locked") for ln in lines)
    assert _note(env, rec["folder"]) is None
    assert git(rec["path"], "rev-parse", "--abbrev-ref", "HEAD") == "u/b-finish"
    assert git(rec["path"], "status", "--porcelain") == ""


def test_a_folder_gone_elsewhere_leaves_the_record_as_it_is(env):
    rec = _held(env, "b-away")
    shutil.move(rec["folder"], os.path.join(env["root"], "somewhere-else"))
    holding.summary()
    assert _record(rec)["state"] == "held"


def test_another_folder_at_its_path_leaves_the_record_as_it_is(env):
    rec = _held(env, "b-other")
    away = os.path.join(env["root"], "moved-by-hand")
    shutil.move(rec["folder"], away)
    os.makedirs(rec["path"])  # something else stands there: no .git of ours
    holding.summary()
    assert _record(rec)["state"] == "held"


# --------------------------------------------------------------------------- #
# Move to Trash
# --------------------------------------------------------------------------- #
def _stopped_trash(env, monkeypatch, name):
    """A held worktree whose Move to Trash stopped after the move: the
    record's last write ("trashed") never happened."""
    rec = _held(env, name)
    real = holding._write

    def stop_before_trashed(rec_dir, r):
        if r.get("state") == "trashed":
            raise OSError("stopped")
        return real(rec_dir, r)

    monkeypatch.setattr(holding, "_write", stop_before_trashed)
    size, err = holding.empty(rec["id"])
    monkeypatch.setattr(holding, "_write", real)
    assert err == ""
    assert _record(rec)["state"] == "trashing"
    assert not os.path.exists(rec["folder"])
    return rec


def _in_trash():
    files = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files")
    return [os.path.join(files, n) for n in os.listdir(files)]


def test_the_next_look_finds_it_in_the_trash(env, monkeypatch):
    rec = _stopped_trash(env, monkeypatch, "t-find")
    (where,) = _in_trash()
    holding.summary()
    now = _record(rec)
    assert now["state"] == "trashed" and now["trash_path"] == where
    # ...so emptying the Trash later forgets it, as for any trashed folder.
    shutil.rmtree(where)
    holding.summary()
    assert holding.read(rec["id"]) is None
    assert _note(env, rec["folder"]) is None and _note(env, rec["path"]) is None


def test_a_trash_emptied_before_the_next_look_is_kept_for_forget(env, monkeypatch):
    # Not found in the Trash: kept and listed for Forget, never dropped by
    # itself (judge 14, W1; test_leftovers_r14).
    rec = _stopped_trash(env, monkeypatch, "t-gone")
    for p in _in_trash():
        shutil.rmtree(p)
    holding.summary()
    now = _record(rec)
    assert now["state"] == "trashed" and now["trash_path"] == ""
    assert [x["id"] for x in holding.lost()] == [rec["id"]]


def test_a_trash_that_cannot_be_read_keeps_it_unsure(env, monkeypatch):
    rec = _stopped_trash(env, monkeypatch, "t-unsure")
    files = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files")
    os.chmod(files, 0)
    try:
        holding.summary()
    finally:
        os.chmod(files, 0o755)
    now = _record(rec)
    assert now["state"] == "trashed" and now["trash_path"] == ""
    assert _note(env, rec["folder"]) is not None  # git's note is kept


def test_another_folder_of_that_name_in_the_trash_is_not_taken_for_it(env, monkeypatch):
    rec = _stopped_trash(env, monkeypatch, "t-twin")
    (where,) = _in_trash()
    shutil.rmtree(where)
    os.makedirs(where)  # a folder of the same name, not this checkout
    holding.summary()
    now = _record(rec)
    assert now["state"] == "trashed" and now["trash_path"] == ""


def test_a_record_left_trashed_with_no_place_is_looked_for_too(env, monkeypatch):
    """What the stop left before this fix: "trashed", trash_path "" (no
    trash_name, which only Windows' Recycle Bin writes)."""
    rec = _stopped_trash(env, monkeypatch, "t-old")
    holding._write(
        os.path.join(holding.root(), rec["id"]),
        dict(_record(rec), state="trashed", trash_path=""),
    )
    (where,) = _in_trash()
    holding.summary()
    assert _record(rec)["trash_path"] == where
    shutil.rmtree(where)
    holding.summary()
    assert holding.read(rec["id"]) is None


def test_a_recycle_bin_record_is_left_as_it_is(env, monkeypatch):
    rec = _stopped_trash(env, monkeypatch, "t-bin")
    holding._write(
        os.path.join(holding.root(), rec["id"]),
        dict(_record(rec), state="trashed", trash_path="", trash_name="Recycle Bin"),
    )
    holding.summary()
    now = _record(rec)
    assert now["trash_path"] == "" and now["state"] == "trashed"
