"""Disk cleanup keeps what "Clear it" keeps (judge 12, blocker 1).

Settings > Disk cleanup (worktree_gc: the look, POST /api/cleanup/collect
and the automatic pass) asks the same rule as the finished-folder clearing
(finished_tidy.unseen_work, at_risk_ignored with output=True): an edit git
was told not to look at, or a commit no branch has, keeps the folder; a
small ignored output file is saved aside before it goes. Real git.
"""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import closed, commit, env, git, ignore, usage

__all__ = ["env"]  # the fixture, shared


def _merged(env, name):
    entry, path = closed(env, name)
    git(env["repo"], "merge", "-q", "--no-ff", "-m", "merge " + name, "u/" + name)
    return entry, path


def _look(env, path):
    items, _bases = gc.classify_all(usage(env), now=time.time() + 40 * gc.DAY)
    found = [i for i in items if gc.norm(i["path"]) == gc.norm(path)]
    assert found, [i["path"] for i in items]
    return found[0]


def test_a_merged_old_folder_is_safe_to_begin_with(env):
    _entry, path = _merged(env, "w1")
    assert _look(env, path)["safe"]


def test_an_edit_git_was_told_not_to_look_at_keeps_it(env):
    entry, path = _merged(env, "w1")
    git(path, "update-index", "--skip-worktree", "README")
    with open(os.path.join(path, "README"), "w") as fh:
        fh.write("my own edit\n")
    item = _look(env, path)
    assert not item["safe"] and ft.K_HIDDEN in item["kept"]
    assert ft.check(entry, usage(env))["why"] == ft.K_HIDDEN  # the same rule


def test_a_commit_no_branch_has_keeps_it(env):
    entry, path = _merged(env, "w1")
    git(path, "checkout", "-q", "--detach")
    commit(path, "try.txt", "an experiment\n")
    git(path, "checkout", "-q", "u/w1")
    item = _look(env, path)
    assert not item["safe"] and ft.K_LOOSE in item["kept"]
    assert ft.check(entry, usage(env))["why"] == ft.K_LOOSE


def test_an_ignored_report_in_out_is_saved_aside_before_it_goes(env):
    _entry, path = _merged(env, "w1")
    ignore(env, "out/")
    os.makedirs(os.path.join(path, "out"))
    with open(os.path.join(path, "out", "report.csv"), "w") as fh:
        fh.write("a,b\n1,2\n")
    item = _look(env, path)
    assert item["safe"] and item["at_risk"]["files"] == ["out/report.csv"]
    dest = gc.save_ignored(item)
    assert open(os.path.join(dest, "ignored", "out", "report.csv")).read() == (
        "a,b\n1,2\n"
    )


def test_a_branch_rebased_twice_with_an_amend_between_is_no_loose_commit(env):
    """Judge 12: an amend in the middle of the first rebase left a commit
    on no branch once the second rebase rewrote it: a false alarm."""
    entry, path = closed(env, "w1")
    commit(path, "second.txt", "two\n")
    commit(env["repo"], "other.txt", "main went on\n")
    git(path, "rebase", "-q", "--exec", "true", "main")  # a first rebase
    # The amend in the middle of a rebase: stop at the first pick, amend.
    git(
        path,
        "-c",
        "sequence.editor=sed -i.bak 1s/^pick/edit/",
        "rebase",
        "-q",
        "-i",
        "main",
    )
    with open(os.path.join(path, "w1.txt"), "a") as fh:
        fh.write("amended\n")
    git(path, "commit", "-q", "-a", "--amend", "--no-edit")
    git(path, "rebase", "--continue")
    commit(env["repo"], "more.txt", "main again\n")
    git(path, "rebase", "-q", "main")  # the second rebase
    assert ft.loose_commits(path, env["repo"], "u/w1") == []
    assert ft.check(entry, usage(env))["ok"]


def test_a_side_branch_squash_merged_and_deleted_lets_the_folder_go(env):
    entry, path = closed(env, "w1")
    git(path, "checkout", "-q", "-b", "side")
    commit(path, "side.txt", "side work\n")
    side = git(path, "rev-parse", "HEAD")
    git(path, "checkout", "-q", "u/w1")
    git(path, "merge", "-q", "--squash", "side")
    git(path, "commit", "-q", "-m", "squashed side")
    git(path, "branch", "-q", "-D", "side")
    assert ft.loose_commits(path, env["repo"], "u/w1") == []
    res = ft.tidy(entry, usage(env))
    assert res["ok"], res
    # Its commit keeps a name under our own prefix.
    assert git(env["repo"], "rev-parse", ft.LANDED_PREFIX + side) == side


def _files(folder, n, at, size=10):
    os.makedirs(folder, exist_ok=True)
    for k in range(n):
        f = os.path.join(folder, "chunk-%d.%08x.js" % (k, k))
        with open(f, "w") as fh:
            fh.write("x" * size)
        os.utime(f, (at, at))


def test_a_hand_made_file_in_a_tool_marked_vendor_is_kept_aside(env):
    entry, path = closed(env, "w1")
    ignore(env, "vendor/")
    old = time.time() - 3 * 3600
    vendor = os.path.join(path, "vendor")
    _files(os.path.join(vendor, "github.com", "x"), 5, old)
    with open(os.path.join(vendor, "modules.txt"), "w") as fh:
        fh.write("# github.com/x v1\n")
    os.utime(os.path.join(vendor, "modules.txt"), (old, old))
    with open(os.path.join(vendor, "github.com", "x", "patch.go"), "w") as fh:
        fh.write("package x // my fix\n")
    res = ft.check(entry, usage(env))
    assert res["ok"] and res["keep"] == ["vendor/github.com/x/patch.go"], res
    # Only the tool's files: nothing kept, the folder goes as before.
    os.remove(os.path.join(vendor, "github.com", "x", "patch.go"))
    res = ft.check(entry, usage(env))
    assert res["ok"] and res["keep"] == [], res


def test_a_big_build_goes_and_a_report_written_apart_is_kept_aside(env):
    entry, path = closed(env, "w1")
    ignore(env, "dist/")
    built = time.time() - 2 * 3600
    _files(os.path.join(path, "dist", "assets"), 1100, built)
    report = os.path.join(path, "dist", "report.csv")
    with open(report, "w") as fh:
        fh.write("a,b\n")
    res = ft.check(entry, usage(env))
    assert res["ok"] and res["keep"] == ["dist/report.csv"], res
    item = _look(env, path)
    assert item["at_risk"]["files"] == ["dist/report.csv"]


def test_a_big_output_folder_that_does_not_look_built_still_stays(env):
    entry, path = closed(env, "w1")
    ignore(env, "out/")
    base = time.time() - 30 * 86400
    for k in range(4):  # written over days, plain names, no build config
        folder = os.path.join(path, "out", "day%d" % k)
        os.makedirs(folder)
        for n in range(300):
            f = os.path.join(folder, "row%d.txt" % n)
            with open(f, "w") as fh:
                fh.write("r" * 20000)
            os.utime(f, (base + k * 86400, base + k * 86400))
    res = ft.check(entry, usage(env))
    assert not res["ok"], res


@pytest.mark.parametrize("beside", [None, "pyproject.toml"])
def test_results_a_script_wrote_at_once_are_no_build(env, beside):
    entry, path = closed(env, "w1")
    ignore(env, "out/")
    at = time.time() - 2 * 3600
    os.makedirs(os.path.join(path, "out"))
    for n in range(1200):
        f = os.path.join(path, "out", "result_%04d.json" % n)
        with open(f, "w") as fh:
            fh.write("{}")
        os.utime(f, (at + n * 0.1, at + n * 0.1))
    gc_ = ft.gc
    if beside:
        open(os.path.join(path, beside), "w").close()
    assert gc_._built_apart(os.path.join(path, "out")) is None


def test_an_ignored_link_comes_back_as_a_link(env):
    entry, path = closed(env, "w1")
    ignore(env, "data")
    os.symlink("/nowhere/shared-data", os.path.join(path, "data"))
    r = ft.tidy(entry, usage(env))
    assert r["ok"], r
    assert not os.path.exists(path)
    from tests.unit.test_finished_tidy import stored

    assert ft.bring_back(stored("w1-1"), prepare=False) is True
    link = os.path.join(path, "data")
    assert os.path.islink(link) and os.readlink(link) == "/nowhere/shared-data"
