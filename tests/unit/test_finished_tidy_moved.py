"""The folder a moved session left behind (``finished_tidy`` and
``placement_handoff.left_from``), against throwaway repositories: it goes
like finished work only while it is exactly as it went and the other
computer still has the copy — and its uncommitted work is kept here too, so
a Reopen after a lost copy brings it all back."""

from __future__ import annotations

import os

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import placement_handoff as Hd
from backend.web.core import placement_moves as PM
from backend.web.core import remote as R

from tests.unit.test_finished_tidy import (  # noqa: F401 — env is a fixture
    closed,
    env,
    git,
    ignore,
    stored,
    usage,
    write,
)


def _moved_work(path):
    """The uncommitted work a session had when it moved: a changed file, a
    new one and a removed one."""
    write(os.path.join(path, "w1.txt"), "changed, not committed\n")
    write(os.path.join(path, "notes", "new.md"), "new, untracked\n")
    os.remove(os.path.join(path, "README"))


@pytest.fixture
def moved(env, monkeypatch):
    """``closed`` + a finished move that left its folder with its work, to
    a mac-mini that lists the copy → (entry, path, device)."""
    entry, path = closed(env, "w1")
    _moved_work(path)
    monkeypatch.setattr(PM, "ensure_loaded", lambda: None)
    rec = {
        "id": "mv1",
        "state": "done",
        "title": "w1",
        "device": "mac-mini",
        "remote_title": "w1",
        "left_folder": path,
        "left_tree": Hd.tree_of(path),
        "finished": 10.0,
    }
    monkeypatch.setattr(Hd, "_DONE", {"mv1": rec})
    dev = {
        "key": "mac-mini",
        "host": "mac-mini",
        "reachable": True,
        "instances_ok": True,
        "instances": [{"title": "w1"}],
    }
    monkeypatch.setitem(R._DEVICES, "mac-mini", dev)
    return entry, path, dev


def _files(path):
    out = {}
    for d, dirs, files in os.walk(path):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in files:
            p = os.path.join(d, f)
            if os.path.basename(p) == ".git":
                continue
            out[os.path.relpath(p, path)] = open(p).read()
    return out


def test_a_moved_folder_as_it_went_goes_and_its_work_comes_back(moved, env):
    entry, path, _dev = moved
    before = _files(path)
    head = git(path, "rev-parse", "HEAD")
    r = ft.tidy(entry, usage(env))
    assert r["ok"], r
    assert not os.path.exists(path)
    mark = stored("w1-1")[ft.MARK]
    assert mark["moved"] == "mv1" and mark["head"] == head
    # The uncommitted work is kept HERE too: a commit of the whole tree on
    # top of HEAD, under the same pin the module already uses.
    pinned = git(env["repo"], "rev-parse", mark["ref"])
    assert pinned == mark["snapshot"] != head
    assert git(env["repo"], "rev-parse", pinned + "^") == head
    # The branch itself never moved.
    assert git(env["repo"], "rev-parse", "refs/heads/u/w1") == head

    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    assert _files(path) == before
    assert git(path, "rev-parse", "HEAD") == head
    # Uncommitted again, as it was: nothing was committed for the person.
    status = {x.strip() for x in git(path, "status", "--porcelain").splitlines()}
    assert status == {"M w1.txt", "D README", "?? notes/"}
    assert git(path, "diff", "--cached", "--name-only") == ""  # nothing staged
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_a_moved_folder_that_changed_since_stays(moved, env):
    entry, path, _dev = moved
    write(os.path.join(path, "w1.txt"), "changed again, after the move\n")
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_MOVED_CHANGED
    assert os.path.isdir(path)
    assert ft.MARK not in stored("w1-1")
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_a_moved_folder_stays_while_the_other_computer_cant_be_asked(moved, env):
    entry, path, dev = moved
    dev["reachable"] = False
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_MOVED_UNSURE
    assert os.path.isdir(path)


def test_a_moved_folder_stays_once_the_copy_there_is_gone(moved, env):
    entry, path, dev = moved
    dev["instances"] = []
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_MOVED_UNSURE
    assert os.path.isdir(path)


def test_the_copy_lost_after_the_tidy_reopen_brings_back_everything(moved, env):
    entry, path, dev = moved
    before = _files(path)
    assert ft.tidy(entry, usage(env))["ok"]
    dev["instances"] = []  # the mac-mini lost its copy
    assert Hd.still_away("w1", path) is None  # so Reopen is allowed
    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    assert _files(path) == before


def test_its_branch_deleted_meanwhile_comes_back_at_head_with_the_work(moved, env):
    entry, path, _dev = moved
    before = _files(path)
    head = git(path, "rev-parse", "HEAD")
    assert ft.tidy(entry, usage(env))["ok"]
    git(env["repo"], "branch", "-D", "u/w1")
    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    assert git(path, "rev-parse", "HEAD") == head  # not the pinned snapshot
    assert _files(path) == before


def test_an_ignored_file_is_kept_aside_and_comes_back(moved, env):
    entry, path, _dev = moved
    ignore(env, ".env")
    write(os.path.join(path, ".env"), "TOKEN=1\n")
    # Ignored files are not in a move's tree: the folder is still as it went.
    assert Hd.tree_of(path) == Hd._DONE["mv1"]["left_tree"]
    before = _files(path)
    assert ft.tidy(entry, usage(env))["ok"]
    kept = stored("w1-1")[ft.MARK]["kept"]
    assert os.listdir(os.path.join(kept, "ignored")) == [".env"]
    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    assert _files(path) == before


def test_a_change_right_before_the_removal_keeps_it(moved, env, monkeypatch):
    entry, path, _dev = moved
    monkeypatch.setattr(
        ft,
        "_before_remove",
        lambda p: write(os.path.join(p, "w1.txt"), "typed in at the last moment\n"),
    )
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_MOVED_CHANGED
    assert open(os.path.join(path, "w1.txt")).read() == "typed in at the last moment\n"
    assert ft.MARK not in stored("w1-1")
    assert not git(env["repo"], "for-each-ref", ft.REF_PREFIX)


def test_uncommitted_work_no_move_left_still_keeps_it(env, monkeypatch):
    monkeypatch.setattr(PM, "ensure_loaded", lambda: None)
    monkeypatch.setattr(Hd, "_DONE", {})
    entry, path = closed(env, "w1")
    write(os.path.join(path, "w1.txt"), "changed\n")
    r = ft.tidy(entry, usage(env))
    assert not r["ok"] and r["why"] == ft.K_UNCOMMITTED
