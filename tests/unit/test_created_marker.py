"""MindFlock leaves a marker in the git admin folder of each worktree it
makes (backend.session.git.created): provable later without the record
store, never in the working folder, and gone with the worktree."""

from __future__ import annotations

import os
import subprocess

from backend.session.git import created


def _git(cwd, *a):
    env = dict(
        os.environ,
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
        GIT_CONFIG_NOSYSTEM="1",
    )
    return subprocess.run(
        ["git", "-C", str(cwd), *a], check=True, env=env, capture_output=True, text=True
    ).stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "acme-api"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a").write_text("a\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "a")
    return repo


def test_the_marker_goes_in_the_admin_folder_and_reads_back(tmp_path, monkeypatch):
    monkeypatch.setattr(
        created, "records_path", lambda: str(tmp_path / "records.jsonl")
    )
    repo = _repo(tmp_path)
    wt = tmp_path / "wt"
    _git(repo, "worktree", "add", "-q", "-b", "u/w1", str(wt))
    created.record_created(str(wt), str(repo), "u/w1", title="w1")
    got = created.read_marker(str(wt))
    assert got and got["branch"] == "u/w1" and got["title"] == "w1"
    assert _git(wt, "status", "--porcelain", "--ignored") == ""  # never in the folder
    admin = os.path.join(str(repo), ".git", "worktrees", "wt", created.MARKER)
    assert os.path.isfile(admin)
    _git(repo, "worktree", "remove", str(wt))
    assert not os.path.exists(admin)  # it goes with the worktree


def test_a_worktree_an_agent_made_has_no_marker(tmp_path):
    repo = _repo(tmp_path)
    wt = tmp_path / "beside"
    _git(repo, "worktree", "add", "-q", "-b", "agent/x", str(wt))
    assert created.read_marker(str(wt)) is None
    assert created.read_marker(str(repo)) is None  # the main checkout is no worktree


def test_a_marker_naming_another_folder_is_not_believed(tmp_path, monkeypatch):
    monkeypatch.setattr(
        created, "records_path", lambda: str(tmp_path / "records.jsonl")
    )
    repo = _repo(tmp_path)
    wt = tmp_path / "wt2"
    _git(repo, "worktree", "add", "-q", "-b", "u/w2", str(wt))
    created.write_marker(str(wt), {"path": str(tmp_path / "elsewhere")})
    assert created.read_marker(str(wt)) is None
