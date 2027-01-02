"""A Recently closed row with nothing left to reopen says so and leaves.

A disk walk in a preview found a deleted session whose folder went to the
Trash and was forgotten, its branch deleted, still listed in Recently
closed as if it could come back. The owner's rule (2027-01-02): when its
folder AND its branch are gone, the row says ``reopenable: false`` with a
``reopen_reason``, and it leaves the list on its own once a week old (the
deleted sessions' age rule). Unsure (a repository that can't be read) is
reopenable.
Both lists say it: ``/api/recently-closed`` and ``/api/recent`` (the web
UI's Recently closed), which ask one question (``reopen_check``).

On the owner's real list the rule took 104 of 446 rows at the first read
after a restart, without a word (2027-01-02): each row that goes is now a
line in removals.log (no title) and counted in a notice ``/api/recent``
carries until the page says it was seen. One of the 104 still had its
branch on a remote as last fetched: something to reopen, so such a row is
reopenable and stays.
"""

from __future__ import annotations

import json
import os
import shutil
import time

from backend.web import server  # noqa: F401 — before env: it patches its store
from backend.web.core import recently_closed as rc
from tests.unit.test_finished_tidy import closed, env, git  # noqa: F401

DAY = 86400.0


def _listed():
    rc._branch_seen.clear()
    return {e["id"]: e for e in json.loads(server.recently_closed().body)}


def _gone(env, name, *, branch_too=True, ago=3600.0):
    entry, path = closed(env, name, ago=ago)
    shutil.rmtree(path)
    git(env["repo"], "worktree", "prune")
    if branch_too:
        git(env["repo"], "branch", "-D", entry["branch"])
    return entry


def test_folder_and_branch_gone_is_nothing_to_reopen(env):
    _gone(env, "w-none")
    row = _listed()["w-none-1"]
    assert row["reopenable"] is False
    assert (
        row["reopen_reason"]
        == rc.NOTHING_TO_REOPEN
        == ("its folder and its branch are gone")
    )
    assert row["exists"] is False


def test_a_branch_still_there_is_reopenable(env):
    _gone(env, "w-branch", branch_too=False)
    row = _listed()["w-branch-1"]
    assert row["reopenable"] is True and row["reopen_reason"] == ""


def test_a_folder_still_there_is_reopenable(env):
    closed(env, "w-here")
    row = _listed()["w-here-1"]
    assert row["reopenable"] is True and row["exists"] is True


def test_a_repository_that_cannot_be_read_is_reopenable(env, tmp_path):
    _gone(env, "w-unsure")
    dot_git = os.path.join(env["repo"], ".git")
    moved = str(tmp_path / "git-aside")
    os.rename(dot_git, moved)
    try:
        row = _listed()["w-unsure-1"]
    finally:
        os.rename(moved, dot_git)
    assert row["reopenable"] is True


def _repo_at(entry, repo):
    def _set(items):
        for e in items:
            if e.get("id") == entry["id"]:
                e["data"]["worktree"]["repo_path"] = repo
        return items

    rc.update(_set)


def test_a_project_on_a_disk_not_connected_is_reopenable(env, tmp_path):
    """The folder its project was in is missing too: a disk not connected,
    not a project deleted — unsure, so reopenable."""
    entry = _gone(env, "w-disk")
    _repo_at(entry, str(tmp_path / "usb-disk" / "code" / "repo"))
    row = _listed()["w-disk-1"]
    assert row["reopenable"] is True and row["reopen_reason"] == ""


def test_a_project_right_under_where_disks_attach_is_reopenable():
    assert rc._project_gone("/Volumes/NoSuchDisk-mf-test") is False
    assert rc._project_gone("/mnt/no-such-disk-mf-test") is False
    assert rc._project_gone("relative/repo") is False
    assert rc._project_gone("") is False


def test_a_project_that_is_gone_is_nothing_to_reopen(env):
    """Its folder is gone and so is its project, while the folder the
    project was in is there: the row says so before anyone presses."""
    _gone(env, "w-noproj", branch_too=False)
    shutil.rmtree(env["repo"])
    row = _listed()["w-noproj-1"]
    assert row["reopenable"] is False
    assert (
        row["reopen_reason"] == rc.PROJECT_GONE == "its folder and its project are gone"
    )


def test_a_gone_project_with_its_folder_still_there_is_reopenable(env):
    closed(env, "w-here-noproj")
    shutil.rmtree(env["repo"])
    row = _listed()["w-here-noproj-1"]
    assert row["exists"] is True and row["reopenable"] is True


def test_a_gone_project_is_not_taken_off_the_list_by_age(env):
    """The age rule is for a folder and a branch both gone; a row whose
    project is gone stays listed, whatever its age."""
    _gone(env, "w-noproj-old", branch_too=False, ago=8 * DAY)
    shutil.rmtree(env["repo"])
    rows = _listed()
    assert rows["w-noproj-old-1"]["reopen_reason"] == rc.PROJECT_GONE
    assert any(e["id"] == "w-noproj-old-1" for e in rc._load_recently_closed())
    assert rc.removed_notice() is None


def test_nothing_to_reopen_leaves_the_list_once_a_week_old(env):
    _gone(env, "w-old", ago=8 * DAY)
    _gone(env, "w-new", ago=6 * DAY)
    _gone(env, "w-kept", branch_too=False, ago=8 * DAY)
    rows = _listed()
    assert "w-old-1" not in rows  # a week old, nothing to reopen: gone
    assert rows["w-new-1"]["reopenable"] is False  # under a week: listed
    assert rows["w-kept-1"]["reopenable"] is True  # its branch: stays
    stored = {e["id"] for e in rc._load_recently_closed()}
    assert "w-old-1" not in stored and {"w-new-1", "w-kept-1"} <= stored


def test_a_row_whose_date_cannot_be_read_stays(env):
    entry = _gone(env, "w-nodate")

    def _undate(items):
        for e in items:
            if e.get("id") == entry["id"]:
                e["closed_at"] = "not a date"
        return items

    rc.update(_undate)
    assert _listed()["w-nodate-1"]["reopenable"] is False
    assert any(e["id"] == "w-nodate-1" for e in rc._load_recently_closed())


def test_the_branch_answer_is_cached_for_a_few_minutes(env, monkeypatch):
    _gone(env, "w-cache")
    calls = []
    real = rc.gitutil.git

    def counted(*a, **k):
        calls.append(a)
        return real(*a, **k)

    monkeypatch.setattr(rc.gitutil, "git", counted)
    rc._branch_seen.clear()
    now = time.time()
    e = {"branch": "u/w-cache"}
    assert rc.nothing_to_reopen(e, False, env["repo"], now)
    assert rc.nothing_to_reopen(e, False, env["repo"], now + 10)
    assert len(calls) == 2  # the local branch, then the remotes' copies
    assert rc.nothing_to_reopen(e, False, env["repo"], now + rc._BRANCH_TTL_S + 1)
    assert len(calls) == 4


def _recent():
    """``/api/recent``'s closed rows by id: the list the web UI's Recently
    closed reads."""
    import asyncio

    rc._branch_seen.clear()
    body = json.loads(asyncio.run(server.recent_list()).body)
    return {r["id"]: r for r in body["rows"] if r.get("source") == "closed"}


def test_the_web_list_says_the_same(env):
    _gone(env, "w-web")
    _gone(env, "w-webkeep", branch_too=False)
    closed(env, "w-webhere")
    rows = _recent()
    assert rows["w-web-1"]["reopenable"] is False
    assert rows["w-web-1"]["reopen_reason"] == rc.NOTHING_TO_REOPEN
    for rid in ("w-webkeep-1", "w-webhere-1"):
        assert rows[rid]["reopenable"] is True and rows[rid]["reopen_reason"] == ""


def test_the_web_list_says_a_gone_project_too(env):
    _gone(env, "w-webnoproj", branch_too=False)
    shutil.rmtree(env["repo"])
    row = _recent()["w-webnoproj-1"]
    assert row["reopenable"] is False and row["reopen_reason"] == rc.PROJECT_GONE


def test_the_web_list_lets_a_week_old_one_go_too(env):
    _gone(env, "w-webold", ago=8 * DAY)
    _gone(env, "w-webnew", ago=6 * DAY)
    rows = _recent()
    assert "w-webold-1" not in rows and rows["w-webnew-1"]["reopenable"] is False
    assert "w-webold-1" not in {e["id"] for e in rc._load_recently_closed()}


# --------------------------------------------------------------------------- #
# A remote copy of the branch is something to reopen
# --------------------------------------------------------------------------- #
def _gone_but_on_a_remote(env, name, remote="origin", ago=8 * DAY):
    entry, path = closed(env, name, ago=ago)
    sha = git(env["repo"], "rev-parse", entry["branch"])
    git(
        env["repo"], "update-ref", "refs/remotes/%s/%s" % (remote, entry["branch"]), sha
    )
    shutil.rmtree(path)
    git(env["repo"], "worktree", "prune")
    git(env["repo"], "branch", "-D", entry["branch"])
    return entry


def test_a_branch_on_a_remote_is_reopenable_and_stays(env):
    _gone_but_on_a_remote(env, "w-remote")
    _gone_but_on_a_remote(env, "w-fork", remote="fork")
    rows = _listed()
    for rid in ("w-remote-1", "w-fork-1"):
        assert rows[rid]["reopenable"] is True and rows[rid]["reopen_reason"] == ""
    web = _recent()
    assert web["w-remote-1"]["reopenable"] is True
    stored = {e["id"] for e in rc._load_recently_closed()}
    assert {"w-remote-1", "w-fork-1"} <= stored


def test_another_branch_on_the_remote_is_not_taken_for_it(env):
    entry = _gone(env, "w-othername", ago=8 * DAY)
    sha = git(env["repo"], "rev-parse", "HEAD")
    # Names that only start or end like it are other branches.
    git(env["repo"], "update-ref", "refs/remotes/origin/%s-2" % entry["branch"], sha)
    git(env["repo"], "update-ref", "refs/remotes/origin/x/%s" % entry["branch"], sha)
    assert "w-othername-1" not in _listed()


# --------------------------------------------------------------------------- #
# A row the age rule takes is said: removals.log and a notice shown once
# --------------------------------------------------------------------------- #
def _removals_lines():
    from backend import config

    path = os.path.join(config.GetConfigDir(), "logs", "removals.log")
    try:
        with open(path, encoding="utf-8") as f:
            return [ln for ln in f if "forget a Recently closed row" in ln]
    except FileNotFoundError:
        return []


def test_each_row_that_goes_is_one_line_in_removals_log_without_its_title(env):
    a = _gone(env, "w-loga", ago=8 * DAY)
    _gone(env, "w-logb", ago=9 * DAY)
    _gone(env, "w-logkeep", ago=2 * DAY)
    _listed()
    lines = _removals_lines()
    assert len(lines) == 2
    assert not any("w-log" in ln for ln in lines)  # neither title nor id
    assert any("closed_at=%s" % a["closed_at"] in ln for ln in lines)
    assert all(rc.NOTHING_TO_REOPEN in ln for ln in lines)
    _listed()
    _recent()
    assert len(_removals_lines()) == 2  # said once per row, not per read


def test_the_list_says_once_how_many_went(env):
    import asyncio

    assert json.loads(asyncio.run(server.recent_list()).body)["removed_notice"] is None
    _gone(env, "w-n1", ago=8 * DAY)
    _gone(env, "w-n2", ago=10 * DAY)
    before = time.time()
    _listed()  # the undo store's list takes them...
    body = json.loads(asyncio.run(server.recent_list()).body)
    note = body["removed_notice"]  # ...and the page's says so
    assert note["count"] == 2 and note["at"] >= before - 1
    assert note["words"] == (
        "2 closed sessions with nothing left to reopen were removed from this list"
    )
    # Another read (a phone, a second tab) never eats it.
    again = json.loads(asyncio.run(server.recent_list()).body)["removed_notice"]
    assert again["count"] == 2
    seen = json.loads(asyncio.run(server.recently_closed_removed_notice_seen()).body)
    assert seen == {"ok": True, "had": True}
    assert json.loads(asyncio.run(server.recent_list()).body)["removed_notice"] is None
    seen = json.loads(asyncio.run(server.recently_closed_removed_notice_seen()).body)
    assert seen["had"] is False
    _gone(env, "w-n3", ago=8 * DAY)
    note = json.loads(asyncio.run(server.recent_list()).body)["removed_notice"]
    assert note["count"] == 1
    assert note["words"] == (
        "1 closed session with nothing left to reopen was removed from this list"
    )
