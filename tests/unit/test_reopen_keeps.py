"""Reopen keeps what the tidy set aside, and touches no other worktree."""

from __future__ import annotations

import datetime as dt
import os
import subprocess
import sys
import time

import pytest

from backend.session.git import created
from backend.web.core import finished_tidy as ft
from backend.web.core import recently_closed as rc
from backend.web.core import worktree_gc as gc


# --------------------------------------------------------------------------- #
# Scratch home, repositories and tmux
# --------------------------------------------------------------------------- #
def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def write(path, text="x\n"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as f:
        f.write(text)


def commit(cwd, name, text="x\n"):
    write(os.path.join(str(cwd), name), text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)
    return git(cwd, "rev-parse", "HEAD")


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A scratch MindFlock home (worktrees root, Recently closed store, kept
    root) and one repository with a ``main`` branch."""
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("[maintenance]\n\tautoDetach = false\n[gc]\n\tautoDetach = false\n")
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "t")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "t@example.com")
    gc._caches.clear()
    monkeypatch.setattr(ft, "_restored", {})
    store = home / "recently_closed.json"
    monkeypatch.setattr(rc, "_path_fn", lambda: (lambda: str(store)))
    srv = sys.modules.get("backend.web.server")
    if srv is not None:
        monkeypatch.setattr(srv, "_recently_closed_path", lambda: str(store))
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "README", "hello\n")
    root = home / "worktrees"
    root.mkdir()
    return {"tmp": tmp_path, "home": home, "repo": str(repo), "root": str(root)}


def closed(env, name, *, spawned=True, ago=3600.0):
    """A worker's worktree with one commit of its own, closed ``ago`` s ago,
    and its Recently closed entry → (entry, path)."""
    path = os.path.join(env["root"], "u", name)
    branch = "u/" + name
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path, "main")
    created.record_created(path, env["repo"], branch, title=name)
    commit(path, name + ".txt", "work of %s\n" % name)
    at = dt.datetime.fromtimestamp(time.time() - ago).astimezone().isoformat()
    entry = {
        "id": "%s-1" % name,
        "title": name,
        "branch": branch,
        "folder": path,
        "in_place": False,
        "closed_at": at,
        "data": {
            "title": name,
            "spawned": spawned,
            "worktree": {
                "repo_path": env["repo"],
                "worktree_path": path,
                "branch_name": branch,
            },
        },
    }
    rc.update(lambda items: items + [entry])
    return entry, path


def stored(entry_id):
    return next(e for e in rc._load_recently_closed() if e["id"] == entry_id)


def usage(env):
    u = gc.Usage(repos=[env["repo"]])
    u.procs = lambda p: ""
    return u


def test_reopen_never_deletes_a_kept_file_it_did_not_put_back(env):
    hook = os.path.join(env["repo"], ".git", "hooks", "post-checkout")
    write(hook, "#!/bin/sh\n[ -f .env ] || cp .env.example .env\nexit 0\n")
    os.chmod(hook, 0o755)
    commit(env["repo"], ".env.example", "API_KEY=changeme\n")
    commit(env["repo"], ".gitignore", ".env\n")
    entry, path = closed(env, "w-env")
    # What the person (or the agent) put in it: the real key.
    write(os.path.join(path, ".env"), "API_KEY=sk-live-the-only-copy\n")
    assert not ft.tidy(entry, usage(env))[
        "ok"
    ]  # its .env exists only here: kept by itself
    r = ft.tidy(entry, usage(env), person=True)  # "Put it away"
    assert r["ok"], r
    assert not os.path.exists(path)
    # 1.0 (after judge 8): the folder moved whole into the holding folder,
    # its .env with it (nothing is kept aside, nothing deleted).
    from backend.web.core import holding

    kept = holding.read(stored("w-env-1")[ft.MARK]["held"])["folder"]
    assert open(os.path.join(kept, ".env")).read().startswith("API_KEY=sk-live")
    assert ft.bring_back(stored("w-env-1"), prepare=False)
    back = open(os.path.join(path, ".env")).read()
    survives = back.startswith("API_KEY=sk-live") or (
        os.path.isfile(os.path.join(kept, ".env"))
    )
    assert survives, (
        "after Reopen the folder's .env is %r and the kept copy of the real "
        "one was deleted" % back
    )


def test_reopen_never_prunes_a_worktree_on_a_drive_that_is_gone(env):
    drive = env["tmp"] / "Volumes" / "ext"
    mine = drive / "big-refactor"
    git(env["repo"], "worktree", "add", "-q", "-b", "mine", str(mine), "main")
    write(str(mine / "staged.py"), "staged, not committed\n")
    git(mine, "add", "staged.py")
    entry, path = closed(env, "w-prune")
    assert ft.tidy(entry, usage(env))["ok"]
    unplugged = env["tmp"] / "Volumes" / "ext-unplugged"
    os.rename(str(drive), str(unplugged))  # the drive is gone
    try:
        assert ft.bring_back(stored("w-prune-1"), prepare=False)
    finally:
        os.rename(str(unplugged), str(drive))  # plugged back in
    cp = subprocess.run(
        ["git", "-C", str(mine), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0 and "staged.py" in cp.stdout, (
        "the hand-made worktree on the external drive is broken after a "
        "Reopen elsewhere: %s" % (cp.stderr.strip() or cp.stdout)
    )


def test_a_folder_that_stayed_keeps_its_newer_file_and_the_copy(tmp_path):
    kept, path = tmp_path / "kept", tmp_path / "wt"
    write(kept / "ignored" / ".env", "old\n")
    write(kept / "ignored" / "same", "s\n")
    write(path / ".env", "newer, mine\n")
    write(path / "same", "s\n")
    assert ft._put_back_files(str(kept), str(path)) == [".env"]
    assert (path / ".env").read_text() == "newer, mine\n"


def test_a_copy_is_never_written_through_a_link(env):
    kept, away = env["tmp"] / "kept", env["tmp"] / "away"
    write(kept / "ignored" / "conf" / "key", "real\n")
    write(away / "key", "someone else's\n")
    os.symlink(str(away), os.path.join(env["repo"], "conf"))
    left = ft._put_back_files(str(kept), env["repo"], rebuilt=True)
    assert left == [os.path.join("conf", "key")]
    assert (away / "key").read_text() == "someone else's\n"


def test_a_tracked_file_is_never_replaced(env):
    kept = env["tmp"] / "kept"
    write(kept / "ignored" / "README", "kept\n")
    assert ft._put_back_files(str(kept), env["repo"], rebuilt=True) == ["README"]
    assert open(os.path.join(env["repo"], "README")).read() == "hello\n"
