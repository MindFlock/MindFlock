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
    moved = str(tmp_path / "drive-not-mounted")
    os.rename(env["repo"], moved)
    try:
        row = _listed()["w-unsure-1"]
    finally:
        os.rename(moved, env["repo"])
    assert row["reopenable"] is True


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
    assert len(calls) == 1
    assert rc.nothing_to_reopen(e, False, env["repo"], now + rc._BRANCH_TTL_S + 1)
    assert len(calls) == 2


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


def test_the_web_list_lets_a_week_old_one_go_too(env):
    _gone(env, "w-webold", ago=8 * DAY)
    _gone(env, "w-webnew", ago=6 * DAY)
    rows = _recent()
    assert "w-webold-1" not in rows and rows["w-webnew-1"]["reopenable"] is False
    assert "w-webold-1" not in {e["id"] for e in rc._load_recently_closed()}
