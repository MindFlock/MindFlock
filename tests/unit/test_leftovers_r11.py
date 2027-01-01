"""The owner's rulings after judge 11, on real repositories:

* E1 — the route moves only rows the dialog listed (``seen``). Its
  keeping of every commit before an Empty is gone since judge 12: Empty is
  Move to Trash now and deletes nothing (test_leftovers_r12).
* E3 — what overwrites a checkout in place keeps it first
  (``holding.keep_worktree``): Rewind, a PR checkout's refresh.
* E4 — ``pristine_checkout`` re-reads its shape after git's checks; a
  record stuck in "moving" whose rename never happened is cleared.
"""

from __future__ import annotations

import ast
import json
import os
import subprocess
import time
from pathlib import Path

from backend.web.core import holding
from backend.web.core import removals

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]


def _refs(gitdir, sha):
    return subprocess.run(
        [
            "git",
            "--git-dir=" + gitdir,
            "for-each-ref",
            "--contains",
            sha,
            "--format=%(refname)",
        ],
        capture_output=True,
        text=True,
    ).stdout.split()


def _worktree(env, name):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", "u/" + name, path)
    return path


# --- the route ---------------------------------------------------------------


def test_the_route_empties_only_rows_the_dialog_listed(env, monkeypatch):
    import asyncio

    from backend.web.core import finished_tidy_driver as drv
    from backend.web.routes import cleanup

    async def owner(_r):
        return True

    monkeypatch.setattr(cleanup, "_owner", owner)
    monkeypatch.setattr(cleanup, "_server", lambda: None)
    monkeypatch.setattr(drv, "_entries", lambda srv: [])
    monkeypatch.setattr(drv, "_log", lambda *a, **k: None)
    a = os.path.join(str(env["tmp"]), "a")
    b = os.path.join(str(env["tmp"]), "b")
    for p in (a, b):
        write(os.path.join(p, "f.txt"), "x\n")
    ra, _ = holding.put(a, "t", kind="put_away")
    rb, _ = holding.put(b, "t", kind="put_away")
    res = asyncio.run(
        cleanup.post_leftovers_empty(
            None, {"ids": [ra["id"], rb["id"]], "seen": {ra["id"]: 0}}
        )
    )
    body = json.loads(res.body)
    assert [e["id"] for e in body["emptied"]] == [ra["id"]]
    assert body["kept"][rb["id"]] == cleanup.K_NOT_SHOWN
    assert os.path.isdir(rb["folder"])
    trash = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files", "a", "f.txt")
    assert open(trash).read() == "x\n"  # in the Trash, whole
    res = asyncio.run(cleanup.post_leftovers_empty(None, {"ids": [rb["id"]]}))
    assert res.status_code == 400 and os.path.isdir(rb["folder"])


# --- E3 ------------------------------------------------------------------------


def test_keep_worktree_keeps_edits_untracked_files_and_the_commits_since(env):
    w = _worktree(env, "w-rewind")
    later = commit(w, "later.txt", "a commit after the checkpoint\n")
    write(os.path.join(w, "later.txt"), "edited, not committed\n")
    write(os.path.join(w, "new.txt"), "untracked\n")
    before = git(w, "status", "--porcelain")
    ref, why = holding.keep_worktree(w, "rewind", "w-rewind")
    assert why == "" and ref.startswith(holding.KEPT_PREFIX + "rewind-")
    assert git(w, "status", "--porcelain") == before  # nothing touched
    common = os.path.join(env["repo"], ".git")
    sha = git(env["repo"], "rev-parse", ref)
    assert git(env["repo"], "show", sha + ":new.txt") == "untracked"
    assert git(env["repo"], "show", sha + ":later.txt") == "edited, not committed"
    assert git(env["repo"], "rev-parse", sha + "^") == later
    row = next(p for p in holding.kept_pins() if p["ref"] == ref)
    assert row["why"] == "w-rewind was rewound: the work it had then was kept first"
    assert ref in _refs(common, later)


def test_rewind_keeps_before_it_resets():
    src = (ROOT / "backend/web/core/flight_kinds/checkpoint.py").read_text()
    body = src.split("def rewind(", 1)[1].split("\ndef ", 1)[0]
    # The reset goes through the one door that moves a branch (judge 14).
    reset = 'how="reset-hard"'
    assert body.index("keep_worktree(") < body.index(reset)
    assert (
        "raise _flights.FlightError"
        in body.split(reset)[0][body.index("keep_worktree(") :]
    )


def test_a_pr_checkout_is_kept_only_when_something_would_be_lost(env):
    w = _worktree(env, "w-pr")
    assert holding.needs_keep(w, "u/w-pr") is False  # main holds its HEAD
    commit(w, "p.txt", "a commit only u/w-pr has\n")
    assert holding.needs_keep(w, "u/w-pr") is True  # -B would move it off
    assert holding.needs_keep(w, "other") is False
    write(os.path.join(w, "draft.txt"), "an edit\n")
    assert holding.needs_keep(w, "other") is True


# --- E4 ------------------------------------------------------------------------


def test_a_file_written_while_git_looked_spoils_the_proof(env, monkeypatch):
    path = os.path.join(env["root"], "w-pristine")
    git(env["repo"], "worktree", "add", "-q", "-b", "u/w-pristine", path)
    assert removals.pristine_checkout(path, env["repo"]) is not None
    real = subprocess.run

    def run(cmd, *a, **kw):
        cp = real(cmd, *a, **kw)
        if "status" in cmd:
            with open(os.path.join(path, "late.txt"), "w") as f:
                f.write("written while git looked\n")
        return cp

    monkeypatch.setattr(removals.subprocess, "run", run)
    assert removals.pristine_checkout(path, env["repo"]) is None


def test_a_record_stuck_moving_is_cleared_only_when_its_rename_never_happened(env):
    hroot = holding.root()
    os.makedirs(hroot, exist_ok=True)
    old = time.time() - 2 * holding.STUCK_S
    there = os.path.join(str(env["tmp"]), "still-here")
    os.makedirs(there)

    def rec_dir(name, at, folder):
        d = os.path.join(hroot, name)
        os.makedirs(d)
        with open(os.path.join(d, holding.RECORD), "w") as f:
            json.dump({"id": name, "state": "moving", "at": at, "folder": folder}, f)
        return d

    stuck = rec_dir("stuck", old, os.path.join(hroot, "stuck", "gone"))
    fresh = rec_dir("fresh", time.time(), os.path.join(hroot, "fresh", "gone"))
    moved = rec_dir("moved", old, there)
    assert holding.clear_stuck() == 1
    assert not os.path.exists(stuck) and os.path.isdir(fresh) and os.path.isdir(moved)
    assert os.path.isdir(there)


def test_the_scan_names_every_overwrite_kind():
    from tests.unit import test_one_delete as one

    words = {
        "git reset --hard": ["reset", "--hard"],
        "git checkout -f/--": ["checkout", "--", "a.py"],
        "git restore": ["restore", "a.py"],
        "git update-ref -d": ["update-ref", "-d", "refs/x"],
        "git rebase --abort": ["rebase", "--abort"],
        "git stash drop": ["stash", "drop"],
        "git worktree prune": ["worktree", "prune"],
        "git gc --prune": ["gc", "--prune=now"],
        "git reflog expire": ["reflog", "expire", "--all"],
    }
    for kind, w in words.items():
        assert one._git_kind(w) == kind, (kind, w)

    # Judge 12: a checkout that writes a tree is found too; one that only
    # makes a branch where HEAD is, and a dict's "checkout" key, are not.
    def kind(src):
        call = ast.parse(src).body[0].value
        words = one._strs(call)
        return one._git_kind(words, one._gitish(call, words))

    assert kind("run('git', 'checkout', '-B', 'b')") == "git checkout <ref>/-B"
    assert kind("_git(p, 'checkout', ref)") == "git checkout <ref>/-B"
    assert kind("_git(p, 'switch', 'main')") == "git switch"
    assert kind("_git(p, 'stash', 'apply', s)") == "git stash apply"
    assert kind("run('git', 'checkout', '-b', 'new')") == ""
    assert kind("raw.get('checkout')") == ""
    assert kind("_near('switch', arg)") == ""


# --- E2: the failed start's two guards, each alone -------------------------------


def _moved_by_hand(env, name):
    old = _worktree(env, name)
    git(old, "checkout", "-q", "--detach")
    work = commit(old, "w.txt", "a commit on a detached HEAD\n")
    moved = os.path.join(str(env["tmp"]), name + "-moved")
    os.rename(old, moved)
    return old, moved, work


def test_a_start_at_a_path_git_notes_for_another_worktree_is_refused(env):
    import pytest

    from backend.session.git.worktree import GitWorktree

    old, moved, _work = _moved_by_hand(env, "w-noted")
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=old, sessionName="n", branchName="u/n"
    )
    with pytest.raises(RuntimeError, match="git still has a note of another worktree"):
        wt.Setup()
    assert not git(env["repo"], "branch", "--list", "u/n")
    assert old in git(env["repo"], "worktree", "list")


def test_the_rollback_never_forgets_a_note_that_was_there_before(env):
    from backend.session.git.worktree import GitWorktree

    old, moved, work = _moved_by_hand(env, "w-rollback")
    wt = GitWorktree(
        repoPath=env["repo"], worktreePath=old, sessionName="n", branchName="u/n"
    )
    wt._noted_before = True  # what the guard read before its worktree add
    wt._rollback_partial_worktree(delete_branch=False)
    assert old in git(env["repo"], "worktree", "list")
    git(env["repo"], "worktree", "repair", moved)
    assert git(moved, "rev-parse", "HEAD") == work


# --- E3: a PR checkout's refresh -------------------------------------------------


def test_a_pr_refresh_keeps_what_the_checkout_held_before_it_resets(env):
    import asyncio
    from datetime import datetime, timezone

    from backend.ticket_ingestion.config import PipelineConfig
    from backend.ticket_ingestion.models import PullRequest
    from backend.ticket_ingestion.pr_provisioner import PRProvisioner

    origin = os.path.join(str(env["tmp"]), "origin.git")
    subprocess.run(["git", "clone", "-q", "--bare", env["repo"], origin], check=True)
    head = git(env["repo"], "rev-parse", "main")
    git(origin, "update-ref", "refs/pull/9/head", head)
    d = os.path.join(str(env["tmp"]), "pr-9")
    subprocess.run(["git", "clone", "-q", origin, d], check=True)
    git(d, "config", "user.email", "t@example.invalid")
    git(d, "config", "user.name", "t")
    git(d, "checkout", "-q", "-b", "feat")
    mine = commit(d, "review.txt", "an agent's commit from the last run\n")
    write(os.path.join(d, "notes.md"), "an agent's notes, not committed\n")
    pr = PullRequest(
        number=9,
        head_ref="feat",
        head_sha=head,
        base_ref="main",
        title="t",
        url="u",
        author="a",
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        repo="org/repo",
        clone_url=origin,
    )
    prov = PRProvisioner(
        PipelineConfig(repo_url=origin, workspace_dir=Path(env["tmp"]))
    )
    asyncio.run(prov._checkout_pr_head(pr, Path(d)))
    assert git(d, "rev-parse", "HEAD") == head  # the branch moved to the PR head
    kept = [
        p
        for p in holding.kept_pins()
        if p["ref"].startswith(holding.KEPT_PREFIX + "pr-refresh-")
    ]
    assert len(kept) == 1
    sha = kept[0]["sha"]
    assert git(d, "show", sha + ":notes.md") == "an agent's notes, not committed"
    assert git(d, "rev-parse", sha + "^") == mine
