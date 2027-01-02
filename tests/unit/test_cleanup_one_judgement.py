"""One judgement for a closed session's folder (the lead's cleanup story,
ruling 3): Left over's Folders list ("can go") and Settings › Disk cleanup
("Can go to Left over") must never disagree about one folder. Both take
``finished_tidy.may_put_away``; these tests judge the SAME folders both ways.

And what the two lists do with such a folder is the same too: it is put
away through the tidy (its Recently closed row stays, marked held, so
Reopen brings it back), never removed with its row.

Every git repository here is a throwaway one under tmp_path; the agents'
leftovers walk is stubbed, so no test scans the developer's real disk."""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import finished_tidy_driver as ftd
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as drv

DAY = 24 * 3600.0


def _git(cwd, *args):
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True)


def _iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()


class _WT:
    def __init__(self, repo, branch):
        self.repo, self.branch = repo, branch

    def GetRepoPath(self):
        return self.repo

    def GetBranchName(self):
        return self.branch

    def IsExistingBranch(self):
        return False


class _Inst:
    def __init__(self, title, path, repo, branch):
        self.Title, self._path, self.Status = title, path, 0
        self.UpdatedAt = dt.datetime.now(dt.timezone.utc)
        self.base_branch = "main"
        self._wt = _WT(repo, branch)

    def GetWorktreePath(self):
        return self._path

    def GetGitWorktree(self):
        return self._wt


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repository with four worktrees MindFlock made, each named by a
    Recently closed entry:

    * ``clean``: closed two months ago, nothing to lose → can go;
    * ``fresh``: closed an hour ago → still in its day's wait;
    * ``dirty``: closed two months ago, a change nobody committed;
    * ``shared``: closed two months ago, but a live session works there."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("[user]\n\tname = t\n\temail = t@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(drv, "_disk_instances", lambda: [])
    monkeypatch.setattr(drv, "_sleeping", lambda: set())
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])
    monkeypatch.setattr(drv, "_ledger_items", lambda *a, **k: [])
    from backend.web.core import cursor_windows

    monkeypatch.setattr(cursor_windows, "_close_cursor_window", lambda path: None)
    drv._report.clear()

    old = time.time() - 60 * DAY
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "f").write_text("1")
    _git(repo, "add", "f")
    _git(repo, "commit", "-q", "-m", "c")
    root = home / "worktrees" / "u"
    paths = {}
    for name in ("clean", "fresh", "dirty", "shared"):
        paths[name] = str(root / name)
        _git(repo, "worktree", "add", "-q", "-b", "u/" + name, paths[name])
    (root / "dirty" / "f").write_text("changed")
    closed = [
        {
            "id": name + "-1",
            "title": name,
            "folder": paths[name],
            "closed_at": _iso(time.time() - 3600 if name == "fresh" else old),
            "data": {"worktree": {"repo_path": str(repo), "branch_name": "u/" + name}},
        }
        for name in paths
    ]

    def save(entries):
        closed[:] = entries

    live = {"shared-live": _Inst("shared-live", paths["shared"], str(repo), "u/shared")}
    srv = SimpleNamespace(
        ENGINE=SimpleNamespace(instances=live),
        _load_recently_closed=lambda: list(closed),
        _save_recently_closed=save,
        log=SimpleNamespace(InfoLog=None, ErrorLog=None),
    )
    return SimpleNamespace(srv=srv, paths=paths, closed=closed, repo=repo)


def _disk(world):
    rep = drv.scan(world.srv, fetch=False, measure=False)
    return {gc.norm(i["path"]): i for i in rep["items"]}


def test_left_over_and_disk_cleanup_agree_on_every_closed_folder(world):
    disk = _disk(world)
    left = ftd.judge(world.srv)
    left_can_go = {gc.norm(i["path"]) for i in left["items"]}
    disk_can_go = {p for p, i in disk.items() if i["safe"]}
    assert left_can_go == disk_can_go == {gc.norm(world.paths["clean"])}

    # And for every folder, the same reason: the one function's.
    usage = ftd._usage(world.srv)
    for e in world.closed:
        v = ft.may_put_away(e, usage)
        item = disk[gc.norm(e["folder"])]
        assert item["closed"] == {"id": e["id"], "title": e["title"]}
        assert item["kept"] == ([] if v["ok"] else [v["why"]]), e["title"]
        assert item["safe"] is bool(v["ok"])


def test_each_closed_folder_says_why_in_the_lists_own_words(world):
    disk = _disk(world)
    by = {name: disk[gc.norm(p)] for name, p in world.paths.items()}
    assert by["clean"]["state"] == gc.SAFE and by["clean"]["blockers"] == []
    assert by["clean"]["safe_reason"].startswith("Nothing to lose")
    # The wait is said in one plain line, with the time it waits.
    assert by["fresh"]["state"] == gc.RECENT
    assert by["fresh"]["blockers"] == [gc.B_RECENT]
    assert by["fresh"]["kept"] == [
        "closed 60 minutes ago: a closed session's folder waits a day before "
        "it can be put away"
    ]
    assert by["dirty"]["blockers"] == [gc.B_UNCOMMITTED]
    assert by["dirty"]["state"] == gc.HOLDS_WORK
    assert by["shared"]["blockers"] == [gc.B_IN_USE]
    assert by["shared"]["state"] == gc.IN_USE
    # "it can still be reopened" is no reason to keep a folder: Reopen
    # brings a put-away folder back.
    assert not any("can still be reopened" in " ".join(i["kept"]) for i in by.values())


def test_the_wait_is_the_tidys_not_the_age_setting(world):
    """A closed folder waits a day (an agent's: 10 minutes), not Disk
    cleanup's "Unused for" days: past its wait it can go, as Left over says."""
    e = next(x for x in world.closed if x["title"] == "fresh")
    later = time.time() + 2 * DAY
    assert ft.may_put_away(e, None, now=time.time())["wait"] is True
    assert ft.may_put_away(e, None, now=later)["wait"] is False
    agent = dict(e, data=dict(e["data"], spawned=True))
    assert ft.wait_words(agent) == "10 minutes"
    assert ft.may_put_away(agent, None, now=time.time() + 11 * 60)["wait"] is False


def test_a_persons_remove_in_disk_cleanup_puts_it_away_and_keeps_its_row(world):
    disk = _disk(world)
    dirty = disk[gc.norm(world.paths["dirty"])]
    res = drv.remove_item(world.srv, dirty["id"], confirm=True)
    assert res["ok"] and res["held"], res
    assert not os.path.exists(world.paths["dirty"])
    row = next(e for e in world.closed if e["id"] == "dirty-1")
    assert row["tidied"]["state"] == "held"  # Reopen brings it back


def test_a_folder_in_use_is_not_put_away_on_request(world):
    disk = _disk(world)
    shared = disk[gc.norm(world.paths["shared"])]
    res = drv.remove_item(world.srv, shared["id"], confirm=True)
    assert not res["ok"] and "in use" in res["error"]
    assert os.path.isdir(world.paths["shared"])


def test_the_background_pass_leaves_closed_folders_to_the_tidy(world):
    """Automatic cleanup never removes a closed session's folder itself: the
    tidy's own pass puts it away (and keeps its row)."""
    res = drv.collect_now(world.srv, by="auto")
    assert res["removed"] == []
    assert all(os.path.isdir(p) for p in world.paths.values())
