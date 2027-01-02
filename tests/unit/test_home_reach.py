"""The home folder (or one above it) is never made the project: not by the
first start, ``mindflock new``, ``mindflock init``, the picker's suggestions,
nor the server's ``init_repo`` (a CLI newcomer's day one, 2027-01-02: run in
~, ``mindflock new`` started an agent in the whole home folder, and
``mindflock init`` then ticked ~ as the project and said "run git init there").
The web's New has the same rule as ``homeOrAbove``."""

from __future__ import annotations

import os
import subprocess

import pytest

from backend import fsutil, init_wizard
from backend.web.core import plain_repo, repo_picker


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "users" / "me"
    h.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(h))
    return h


def test_home_reach_says_home_above_or_neither(home):
    assert fsutil.home_reach(home) == "home"
    assert fsutil.home_reach(str(home) + "/") == "home"
    assert fsutil.home_reach("~") == "home"
    assert fsutil.home_reach(home.parent) == "above"
    assert fsutil.home_reach("/") == "above"
    (home / "notes").mkdir()
    assert fsutil.home_reach(home / "notes") == ""
    mel = home.parent / "mel"  # a sibling whose name starts like it
    mel.mkdir()
    assert fsutil.home_reach(mel) == ""
    link = home.parent / "link-to-me"
    link.symlink_to(home)
    assert fsutil.home_reach(link) == "home"


def test_init_never_ticks_the_home_folder_nor_says_git_init_there(home):
    st = init_wizard.readiness([], str(home))
    assert st["folder"] == "" and st["folder_wide"] == str(home) and not st["done"]
    text = "\n".join(init_wizard.steps_block(st, "init"))
    assert "✗ 3. Pick a project folder" in text
    assert "is your whole home folder — cd into your project's folder" in text
    assert "git init" not in text
    # A suggestion of ~ (the folder init was run in) says the same.
    st = init_wizard.readiness([], "")
    text = "\n".join(
        init_wizard.steps_block(
            st, "init", suggestion={"path": str(home), "is_git": False}
        )
    )
    assert "git init" not in text and "whole home folder" in text
    # A real plain project still gets its git init advice.
    (home / "notes").mkdir()
    st = init_wizard.readiness([], str(home / "notes"))
    assert "has no git yet — run git init there" in "\n".join(
        init_wizard.steps_block(st, "init")
    )


def test_the_picker_never_suggests_the_home_folder(home):
    repo = home / "code" / "app"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    got = repo_picker.suggest_repos(recent_paths=[str(home), str(repo)])
    paths = [g["path"] for g in got]
    assert os.path.realpath(repo) in paths
    assert os.path.realpath(home) not in paths


def test_the_server_never_makes_the_home_folder_a_git_project(home):
    for where, words in ((home, "is your whole home folder"), (home.parent, "holds")):
        with pytest.raises(ValueError, match=words):
            plain_repo._prepare_plain_repo(str(where), init_repo=True)
        assert not (where / ".git").exists()
