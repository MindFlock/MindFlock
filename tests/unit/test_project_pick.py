"""T-083: the first run's "Which project?" step on the server
(``core.project_pick``, ``routes/projects.py``): each suggested repo's branch,
when it last changed and whether it is on GitHub, the list most recently
changed first, and Clone from a URL (never prompting; a refused or failed
clone leaves nothing behind)."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import project_pick as pick

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git not installed")

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}


def git(*args, cwd=None):
    env = dict(os.environ, **GIT_ENV)
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


def make_repo(path, branch="main", remote=""):
    os.makedirs(path)
    git("init", "-q", "-b", branch, path)
    with open(os.path.join(path, "README"), "w") as fh:
        fh.write("hi\n")
    git("add", ".", cwd=path)
    git("commit", "-q", "-m", "first", cwd=path)
    if remote:
        git("remote", "add", "origin", remote, cwd=path)
    return str(path)


def age(path, seconds_ago):
    """Make every file under .git look `seconds_ago` old."""
    import time

    t = time.time() - seconds_ago
    for root, _dirs, files in os.walk(os.path.join(path, ".git")):
        for f in files:
            os.utime(os.path.join(root, f), (t, t))


# --- activity ----------------------------------------------------------------


@needs_git
def test_branch_change_time_and_github_from_the_git_files(tmp_path):
    repo = make_repo(
        tmp_path / "api", branch="trunk", remote="git@github.com:acme/api.git"
    )
    gdir = pick.git_dir(repo)
    assert gdir == os.path.join(repo, ".git")
    assert pick.head_branch(gdir) == "trunk"
    assert pick.origin_url(gdir) == "git@github.com:acme/api.git"
    assert pick.changed_at(repo, gdir) > 0


def test_github_remote_forms():
    assert pick.is_github("https://github.com/acme/api")
    assert pick.is_github("git@github.com:acme/api.git")
    assert pick.is_github("ssh://git@github.com/acme/api.git")
    assert not pick.is_github("https://gitlab.com/acme/api")
    assert not pick.is_github("https://notgithub.com.evil/acme")
    assert not pick.is_github("")


@needs_git
def test_a_worktree_reads_its_own_head_and_the_shared_config(tmp_path):
    repo = make_repo(tmp_path / "api", remote="https://github.com/acme/api")
    wt = str(tmp_path / "wt")
    git("worktree", "add", "-q", "-b", "feature", wt, cwd=repo)
    gdir = pick.git_dir(wt)
    assert gdir and gdir != os.path.join(wt, ".git")
    assert pick.head_branch(gdir) == "feature"
    assert pick.is_github(pick.origin_url(gdir))


@needs_git
def test_the_list_puts_the_most_recently_changed_repo_first(tmp_path):
    old = make_repo(tmp_path / "old")
    new = make_repo(tmp_path / "new", remote="https://github.com/acme/new")
    plain = tmp_path / "notes"
    plain.mkdir()
    age(old, 3 * 86400)
    age(new, 600)
    rows = pick.with_activity(
        [
            {"path": str(plain), "name": "notes", "is_git": False, "source": "recent"},
            {"path": old, "name": "old", "is_git": True, "source": "recent"},
            {"path": new, "name": "new", "is_git": True, "source": "nearby"},
        ]
    )
    assert [r["name"] for r in rows] == ["new", "old", "notes"]
    assert rows[0]["branch"] == "main" and rows[0]["github"] is True
    assert rows[1]["github"] is False
    assert rows[2]["branch"] == ""
    assert rows[0]["changed_at"] > rows[1]["changed_at"]
    # The suggestion's own keys ride along untouched.
    assert rows[0]["source"] == "nearby"


def test_a_vanished_folder_does_not_break_the_list(tmp_path):
    rows = pick.with_activity(
        [{"path": str(tmp_path / "gone"), "name": "gone", "is_git": True}]
    )
    assert rows[0]["branch"] == "" and rows[0]["changed_at"] == 0.0


# --- clone -------------------------------------------------------------------


def test_the_folder_a_url_clones_into():
    assert pick.repo_name("git@github.com:acme/api.git") == "api"
    assert pick.repo_name("https://github.com/acme/web/") == "web"
    assert pick.repo_name("https://example.com/a/b c.git") == "b-c"
    assert pick.repo_name("") == ""


def test_urls_git_would_not_take_are_refused_before_git_runs(tmp_path):
    for url in ("", "api", "--upload-pack=touch /tmp/x", "-x", "https://a b"):
        assert not pick.valid_url(url), url
        with pytest.raises(pick.CloneError) as err:
            pick.clone(url, str(tmp_path / "x"))
        assert err.value.status == 400
    assert not (tmp_path / "x").exists()
    assert pick.valid_url("https://github.com/acme/api")
    assert pick.valid_url("git@github.com:acme/api.git")
    assert pick.valid_url("file:///srv/repos/api.git")


@needs_git
def test_clone_a_local_repo_into_a_new_folder(tmp_path):
    src = make_repo(tmp_path / "src")
    dest = tmp_path / "code" / "api"
    made = pick.clone("file://" + src, str(dest))
    assert made["path"] == str(dest)
    assert made["name"] == "api" and made["is_git"] is True
    assert made["branch"] == "main"
    assert (dest / "README").read_text() == "hi\n"


@needs_git
def test_a_folder_with_something_in_it_is_a_409(tmp_path):
    src = make_repo(tmp_path / "src")
    dest = tmp_path / "taken"
    dest.mkdir()
    (dest / "keep.txt").write_text("mine")
    with pytest.raises(pick.CloneError) as err:
        pick.clone("file://" + src, str(dest))
    assert err.value.status == 409
    assert (dest / "keep.txt").read_text() == "mine"


@needs_git
def test_a_failed_clone_says_why_and_leaves_no_folder(tmp_path):
    dest = tmp_path / "code" / "nope"
    with pytest.raises(pick.CloneError) as err:
        pick.clone("file://" + str(tmp_path / "missing"), str(dest))
    assert str(err.value).startswith("The clone didn't work: ")
    assert not dest.exists()


# --- the routes ----------------------------------------------------------------

client = TestClient(server.app)


@needs_git
def test_get_recent_lists_the_suggestions_with_their_activity(tmp_path, monkeypatch):
    repo = make_repo(tmp_path / "api", remote="https://github.com/acme/api")
    monkeypatch.setattr(server, "_recent_repo_paths", lambda: [repo])
    r = client.get("/api/repos/recent")
    assert r.status_code == 200
    body = r.json()
    assert body["git"] is True
    first = body["repos"][0]
    assert first["path"] == os.path.realpath(repo)
    assert body["home"] == os.path.realpath(os.path.expanduser("~"))
    assert first["branch"] == "main" and first["github"] is True
    assert first["changed_at"] > 0


@needs_git
def test_post_clone(tmp_path):
    src = make_repo(tmp_path / "src")
    dest = tmp_path / "code" / "api"
    r = client.post(
        "/api/repos/clone", json={"url": "file://" + src, "path": str(dest)}
    )
    assert r.status_code == 201, r.text
    assert r.json()["path"] == str(dest)
    r = client.post(
        "/api/repos/clone", json={"url": "file://" + src, "path": str(dest)}
    )
    assert r.status_code == 409
    r = client.post(
        "/api/repos/clone", json={"url": "nope", "path": str(tmp_path / "y")}
    )
    assert r.status_code == 400 and "git URL" in r.json()["error"]
