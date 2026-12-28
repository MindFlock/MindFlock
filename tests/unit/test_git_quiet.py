"""MindFlock's background git runs no hook of the checked-out branch
(backend/git_quiet.py); commit, push and checkout keep the person's."""

from __future__ import annotations

import asyncio
import os
import subprocess

import pytest

from backend import compat, git_quiet

pytestmark = pytest.mark.skipif(compat.IS_WINDOWS, reason="sh hooks")
ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    d = tmp_path / "r"
    hooks = d / ".githooks"
    hooks.mkdir(parents=True)
    ran = tmp_path / "ran"
    for name in ("post-index-change", "reference-transaction", "pre-commit"):
        h = hooks / name
        h.write_text('#!/bin/sh\necho %s >> "%s"\n' % (name, ran))
        h.chmod(0o755)

    def git(*a, **kw):
        return subprocess.run(
            ["git", "-C", str(d), *a], check=True, capture_output=True, text=True, **kw
        )

    git("init", "-q")
    git("config", "core.hooksPath", ".githooks")
    (d / "a").write_text("1")
    git.ran = lambda: ran.read_text().split() if ran.exists() else []
    git.dir = d
    return git


def _touch(repo):
    os.utime(repo.dir / "a", (1, 1))


def test_reading_and_moving_refs_runs_no_hook(repo):
    repo("add", "-A")
    _touch(repo)
    repo("status")
    repo("update-index", "--refresh")
    assert repo.ran() == []

    async def later():
        p = await asyncio.create_subprocess_exec("git", "-C", str(repo.dir), "status")
        await p.wait()

    _touch(repo)
    asyncio.run(later())
    assert repo.ran() == []


def test_a_commit_still_runs_the_persons_hooks(repo):
    repo("add", "-A")
    repo("commit", "-q", "-m", "x")
    assert "pre-commit" in repo.ran()
    before = len(repo.ran())
    repo("branch", "b")
    assert len(repo.ran()) == before


def test_git_still_reports_the_real_hooks_folder(repo):
    assert repo("config", "core.hooksPath").stdout.strip() == ".githooks"
    assert repo("rev-parse", "--git-path", "hooks").stdout.strip() == ".githooks"


def test_the_callers_own_git_settings_stay(repo):
    env = {
        **os.environ,
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "alias.hi",
        "GIT_CONFIG_VALUE_0": "log --oneline -n0",
    }
    out = git_quiet.no_hooks_env(env)
    assert out["GIT_CONFIG_COUNT"] == "2" and out["GIT_CONFIG_KEY_0"] == "alias.hi"
    assert "GIT_CONFIG_KEY_1" not in env


@pytest.mark.parametrize(
    "argv,want",
    [
        (["git", "status"], True),
        (["/usr/bin/git", "-C", "commit", "-c", "a=b", "diff"], True),
        (["git", "-C", "/x", "push"], False),
        (["git", "worktree", "remove", "x"], True),
        (["git", "worktree", "add", "x"], False),
        (["git", "config", "-l"], False),
        (["git"], False),
        (["ls", "status"], False),
        ("git status", False),
    ],
)
def test_which_commands(argv, want):
    assert git_quiet.quiet(argv) is want
