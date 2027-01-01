"""Merged branches of agents' gone sessions: pinned, then removed — and
every branch that might still matter stays.

Real git in a scratch repository: a merged agent branch goes and its pin
holds the commit; unmerged, checked-out, stashed, base, live and the
person's branches stay; a pin goes after 30 days but never on a clock that
jumped; cleanup off and a missing repository do nothing.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from backend.web.core import branch_tidy as bt


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    r = tmp_path / "acme-api"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.invalid")
    git(r, "config", "user.name", "t")
    (r / "a.txt").write_text("a\n")
    git(r, "add", "a.txt")
    git(r, "commit", "-qm", "base")
    return r


def branch_with_commit(repo, name, merge=False):
    git(repo, "checkout", "-qb", name)
    (repo / (name.replace("/", "_") + ".txt")).write_text(name)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", name)
    git(repo, "checkout", "-q", "main")
    if merge:
        git(repo, "merge", "-q", "--no-ff", "-m", "merge " + name, name)
    return git(repo, "rev-parse", "refs/heads/" + name)


def has(repo, ref):
    return (
        subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "-q", ref],
            capture_output=True,
        ).returncode
        == 0
    )


def test_a_merged_agent_branch_goes_and_its_commit_is_pinned(repo):
    sha = branch_with_commit(repo, "w1", merge=True)
    out = bt.tidy_repo(str(repo), {"w1": {"base": "main"}})
    assert out["removed"] == [("w1", sha)]
    assert not has(repo, "refs/heads/w1")
    pins = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", bt.PIN_PREFIX)
    assert pins.endswith("/w1 " + sha)
    # Hidden: not in the branch list.
    assert "w1" not in git(repo, "branch", "--list")


def test_an_unmerged_branch_stays(repo):
    branch_with_commit(repo, "w2")
    out = bt.tidy_repo(str(repo), {"w2": {"base": "main"}})
    assert out["removed"] == []
    assert has(repo, "refs/heads/w2")
    assert "on no base branch or remote" in out["kept"][0][1]


def test_a_branch_on_a_remote_only_counts_as_merged(repo, tmp_path):
    """Pushed work is safe too: every commit is on the remote."""
    remote = tmp_path / "remote.git"
    git(repo, "init", "-q", "--bare", str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    sha = branch_with_commit(repo, "w3")
    git(repo, "push", "-q", "origin", "w3")
    out = bt.tidy_repo(str(repo), {"w3": {"base": "main"}})
    assert out["removed"] == [("w3", sha)]


def test_checked_out_stashed_live_and_base_branches_stay(repo, tmp_path):
    branch_with_commit(repo, "busy", merge=True)
    git(repo, "worktree", "add", "-q", str(tmp_path / "wt"), "busy")
    branch_with_commit(repo, "stashy", merge=True)
    git(repo, "checkout", "-q", "stashy")
    (repo / "a.txt").write_text("changed\n")
    git(repo, "stash", "-q")
    git(repo, "checkout", "-q", "main")
    branch_with_commit(repo, "alive", merge=True)
    out = bt.tidy_repo(
        str(repo),
        {b: {"base": "main"} for b in ("busy", "stashy", "alive", "main")},
        live={"alive"},
    )
    assert out["removed"] == []
    kept = dict(out["kept"])
    assert kept["busy"] == "a folder has it checked out"
    assert kept["stashy"] == "a stash was made on it"
    assert kept["alive"] == "a session still works on it"
    assert kept["main"] in ("a folder has it checked out", "it is a base branch")
    for b in ("busy", "stashy", "alive", "main"):
        assert has(repo, "refs/heads/" + b)


def test_a_branch_that_moved_after_the_check_stays(repo, monkeypatch):
    """Two servers, or a person committing meanwhile: the delete is
    conditional on the commit that was checked."""
    branch_with_commit(repo, "race", merge=True)
    real = bt._sha
    calls = []

    other = real(str(repo), "main~1")
    assert other and other != real(str(repo), "refs/heads/race")

    def stale(r, ref):
        calls.append(ref)
        return other if ref == "refs/heads/race" else real(r, ref)

    monkeypatch.setattr(bt, "_sha", stale)
    monkeypatch.setattr(bt, "_unmerged", lambda r, s, b: 0)
    out = bt.tidy_repo(str(repo), {"race": {"base": "main"}})
    assert out["removed"] == []
    assert has(repo, "refs/heads/race")


def test_a_commit_that_cant_be_read_never_deletes(repo, monkeypatch):
    """git takes an all-zero old value as "no check": never pass one."""
    branch_with_commit(repo, "zeros", merge=True)
    real = bt._sha
    monkeypatch.setattr(
        bt,
        "_sha",
        lambda r, ref: "0" * 40 if ref == "refs/heads/zeros" else real(r, ref),
    )
    monkeypatch.setattr(bt, "_unmerged", lambda r, s, b: 0)
    out = bt.tidy_repo(str(repo), {"zeros": {"base": "main"}})
    assert out["removed"] == []
    assert has(repo, "refs/heads/zeros")


def test_pins_expire_after_30_days_never_on_a_clock_that_jumped(repo):
    sha = git(repo, "rev-parse", "HEAD")
    old = bt.PIN_PREFIX + "20200101/old"
    future = bt.PIN_PREFIX + "29990101/future"
    fresh = bt.PIN_PREFIX + bt._stamp(time.time()) + "/fresh"
    for ref in (old, future, fresh):
        git(repo, "update-ref", ref, sha)
    gone = bt.expire_pins(str(repo))
    assert gone == [old]
    assert has(repo, future) and has(repo, fresh)


def test_a_missing_repository_does_nothing(tmp_path):
    """A drive that isn't mounted: everything looks gone; remove nothing."""
    out = bt.tidy_repo(str(tmp_path / "not-mounted"), {"w": {}})
    assert out == {"removed": [], "kept": [], "unpinned": [], "pins_kept": []}


def test_gather_needs_both_records(monkeypatch, tmp_path):
    """MindFlock cut it AND an agent's session used it; the person's
    branches and branches no record names never become candidates."""
    from backend.session.git import created
    from backend.web.core import finished_children as fc
    from backend.web.core import worktree_gc_driver as wgd

    repo = str(tmp_path)
    recs = {
        "/w/1": {
            "path": "/w/1",
            "repo": repo,
            "branch": "agent-merged",
            "existing_branch": False,
        },
        "/w/2": {
            "path": "/w/2",
            "repo": repo,
            "branch": "theirs",
            "existing_branch": True,
        },
        "/w/3": {
            "path": "/w/3",
            "repo": repo,
            "branch": "person-session",
            "existing_branch": False,
        },
        "/w/4": {
            "path": "/w/4",
            "repo": repo,
            "branch": "still-closed",
            "existing_branch": False,
        },
    }
    monkeypatch.setattr(created, "load_records", lambda: recs)

    def entry(branch, spawned, tidied=False, folder=""):
        e = {
            "data": {"spawned": spawned, "worktree": {"branch_name": branch}},
            "folder": folder,
        }
        if tidied:
            e["tidied"] = {"ref": "refs/mindflock/tidied/x", "state": "gone"}
        return e

    monkeypatch.setattr(
        wgd,
        "_closed_entries",
        lambda srv: [
            entry("agent-merged", True, tidied=True),
            entry("theirs", True, tidied=True),
            entry("person-session", False, tidied=True),
            entry("still-closed", True, tidied=False),
        ],
    )
    monkeypatch.setattr(wgd, "_disk_instances", lambda: [])
    monkeypatch.setattr(fc, "_load", lambda: {})
    by_repo, live = bt.gather(None)
    cands = by_repo.get(os.path.realpath(repo), {})
    assert set(cands) == {"agent-merged", "still-closed"}
    # A closed session not tidied still needs its branch for Reopen.
    assert "still-closed" in live and "agent-merged" not in live


def test_cleanup_off_stops_it(monkeypatch):
    from backend.web.core import made_by_us

    monkeypatch.setattr(made_by_us, "_mode_off", lambda: True)
    monkeypatch.setattr(bt, "gather", lambda srv: pytest.fail("must not look"))
    assert bt.pass_once(None) == {"removed": [], "kept": []}


def test_an_expired_pin_a_branch_still_holds_goes_and_the_only_copy_stays(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
    )

    def g(*a):
        return subprocess.run(
            ["git", "-C", str(repo), *a],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        ).stdout.strip()

    (repo / "a").write_text("a\n")
    g("add", "-A")
    g("commit", "-qm", "a")
    held = g("rev-parse", "HEAD")
    g("checkout", "-q", "--orphan", "lone")
    (repo / "b").write_text("b\n")
    g("add", "-A")
    g("commit", "-qm", "b")
    lone = g("rev-parse", "HEAD")
    g("checkout", "-q", "main")
    g("branch", "-D", "lone")
    g("update-ref", bt.PIN_PREFIX + "20200101/w1", held)
    g("update-ref", bt.PIN_PREFIX + "20200101/w2", lone)
    kept = []
    gone = bt.expire_pins(str(repo), now=time.time(), kept=kept)
    assert gone == [bt.PIN_PREFIX + "20200101/w1"]
    assert [r for r, _ in kept] == [bt.PIN_PREFIX + "20200101/w2"]
    assert g("for-each-ref", bt.PIN_PREFIX).endswith("20200101/w2")
