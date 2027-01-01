"""Leftovers across versions and servers (what judge 4 couldn't test):

* what 0.21.0 to 0.24.2 left (closed folders, Disk cleanup's saved patches,
  pins under ``refs/mindflock/``) stays valid under this version;
* a downgrade to any of them after a tidy loses nothing, and the upgrade back
  rebuilds the folder with its work;
* two servers on one home remove each folder once and keep every one with
  work.

The old versions run as themselves: their ``backend/`` is taken from the
tag (``git archive``) and run in a child process on the same scratch home.
A checkout without the tags (a shallow clone) skips those. Scratch homes,
repos and trees under the short temp root (tests/short_tmp.py) only; TMUX unset; no tmux, no server.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from tests import short_tmp

ROOT = Path(__file__).resolve().parents[2]


def git(cwd, *args, check=True) -> str:
    cp = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check
    )
    return cp.stdout.strip()


def _env(home: Path, tree: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
    env.update(
        MINDFLOCK_HOME=str(home),
        MINDFLOCK_ASSISTANT_DIR=str(home.parent / "assistant"),
        PYTHONPATH=str(tree),
        MINDFLOCK_AUTH="0",
    )
    env.pop("CS_WEB_MODE", None)
    return env


def _run(tree: Path, home: Path, code: str) -> dict:
    """Run ``code`` with ``tree``'s backend on ``home`` → the JSON it prints
    last."""
    cp = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(tree),
        env=_env(home, tree),
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert cp.returncode == 0, cp.stderr[-3000:]
    return json.loads(cp.stdout.strip().splitlines()[-1])


#: The releases whose leftovers this version must take as they are.
OLD_TAGS = ("v0.21.0", "v0.22.1", "v0.23.1", "v0.24.0", "v0.24.2")


@pytest.fixture(scope="module")
def old_trees():
    base = Path(short_tmp.mkdtemp("lv-old-"))
    trees = {}
    try:
        for tag in OLD_TAGS:
            have = subprocess.run(
                [
                    "git",
                    "-C",
                    str(ROOT),
                    "rev-parse",
                    "-q",
                    "--verify",
                    tag + "^{commit}",
                ],
                capture_output=True,
            )
            if have.returncode:
                continue
            t = base / tag
            t.mkdir()
            arch = subprocess.run(
                ["git", "-C", str(ROOT), "archive", tag, "backend"],
                capture_output=True,
                check=True,
            )
            subprocess.run(["tar", "-x", "-C", str(t)], input=arch.stdout, check=True)
            trees[tag] = t
        yield trees
    finally:
        shutil.rmtree(base, ignore_errors=True)


@pytest.fixture
def home(monkeypatch):
    base = Path(short_tmp.mkdtemp("lv-"))
    h = base / "home"
    (h / "worktrees").mkdir(parents=True)
    (base / "assistant").mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(base / "assistant"))
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    # The holding folder at its real place, beside worktrees/ in this home,
    # so an old version running on the home meets it where it would.
    monkeypatch.delenv("MINDFLOCK_HELD_DIR", raising=False)
    from backend.web.core import finished_tidy as ft

    ft._restored.clear()
    try:
        yield h
    finally:
        ft._restored.clear()
        shutil.rmtree(base, ignore_errors=True)


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    (path / ".gitignore").write_text(".env.local\nnode_modules/\n")
    (path / "a.txt").write_text("a\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "a")
    return path


def _worktree(repo: Path, home: Path, name: str) -> Path:
    wt = home / "worktrees" / ("%s_0123456789abcdef" % name)
    git(repo, "worktree", "add", "-q", "-b", name, str(wt))
    (wt / ("%s.txt" % name)).write_text(name + "\n")
    git(wt, "add", "-A")
    git(wt, "commit", "-qm", name)
    return wt


def _entry(wt: Path, repo: Path, eid: str) -> dict:
    closed = time.time() - 7200
    return {
        "id": eid,
        "title": eid,
        "folder": str(wt),
        "closed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(closed)),
        "data": {
            "spawned": True,
            "worktree": {
                "worktree_path": str(wt),
                "repo_path": str(repo),
                "branch_name": wt.name.split("_")[0],
            },
        },
    }


def _store(entries) -> None:
    from backend.web.core import recently_closed as rc

    rc._save_recently_closed(list(entries))


def _stored(eid: str) -> dict:
    from backend.web.core import recently_closed as rc

    return next(e for e in rc._load_recently_closed() if e.get("id") == eid)


def _nothing_runs():
    from backend.web.core import worktree_gc as gc

    u = gc.Usage()
    u.procs = lambda p: ""
    return u


def _digest(folder: Path) -> dict:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _refs(repo: Path) -> dict:
    out = git(
        repo, "for-each-ref", "--format=%(refname) %(objectname)", "refs/mindflock/"
    )
    return dict(line.split(" ", 1) for line in out.splitlines() if line)


# --------------------------------------------------------------------------- #
# What 0.24.0 / 0.24.2 left stays valid
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("tag", OLD_TAGS)
def test_what_an_old_version_left_stays_valid(tag, old_trees, home):
    """A home as 0.24.x left it: a closed clean folder, a closed folder with
    an edit, a patch its Disk cleanup saved under ``kept-work/``, a
    checkpoint pin and a PR pin (names from the old code; the checkpoint
    holds a commit no branch has). This version's passes (the tidy, its
    slim, the strays, the branch tidy) leave every old pin at its commit and
    every saved patch byte for byte; the edit stays; the clean folder goes
    and Reopen rebuilds it."""
    if tag not in old_trees:
        pytest.skip("no tag %s in this checkout" % tag)
    from backend.web.core import branch_tidy, finished_tidy as ft, kept_work as kw

    repo = _repo(home.parent / "repo")
    clean, dirty = _worktree(repo, home, "clean"), _worktree(repo, home, "dirty")
    (dirty / "a.txt").write_text("an edit nobody committed\n")
    only = git(
        repo, "commit-tree", "-m", "checkpoint", "-p", "HEAD", git(repo, "write-tree")
    )
    made = _run(
        old_trees[tag],
        home,
        """
import json, subprocess
from backend.web.core import worktree_gc as gc, recently_closed as rc
from backend.web.core.flight_kinds import checkpoint
from backend.ticket_ingestion import pr_provisioner as pr
saved = gc.save_work({"path": %(dirty)r, "kind": gc.KIND_WORKTREE, "repo": %(repo)r, "branch": "dirty", "tracked_changes": 1})
assert saved["patch"], saved
refs = {checkpoint.ref_of({"id": "f1"}, {"id": "s1"}): %(only)r, pr.PR_REF_PREFIX + "7": "main"}
for ref, at in refs.items():
    subprocess.run(["git", "-C", %(repo)r, "update-ref", ref, at], check=True)
rc._save_recently_closed(%(entries)r)
print(json.dumps({"saved": saved, "kept_root": gc.kept_root()}))
"""
        % {
            "dirty": str(dirty),
            "repo": str(repo),
            "only": only,
            "entries": [_entry(clean, repo, "c"), _entry(dirty, repo, "d")],
        },
    )
    kept_root = Path(made["kept_root"])
    patches = {p.name: _digest(p) for p in kept_root.iterdir() if p.is_dir()}
    assert patches, made
    pins = _refs(repo)
    assert len(pins) == 2, pins

    res = ft.pass_once([_stored("c"), _stored("d")], _nothing_runs())
    ft.sweep_strays([str(home / "worktrees")], (), _nothing_runs(), time.time())
    branch_tidy.pass_once()
    kw.scan(fresh=True)

    assert res["tidied"] == [str(clean)], res
    now = _refs(repo)
    assert {k: now.get(k) for k in pins} == pins, "an old pin moved or went"
    # 1.0: the only new refs are the holding folder's own pins.
    assert all(k.startswith("refs/mindflock/held/") for k in set(now) - set(pins)), now
    assert {
        p.name: _digest(p)
        for p in kept_root.iterdir()
        if p.is_dir() and p.name != ft.KEPT_SUBDIR
    } == patches
    assert (dirty / "a.txt").read_text() == "an edit nobody committed\n"
    assert ft.bring_back(_stored("c"), prepare=False) is True
    assert (clean / "clean.txt").read_text() == "clean\n"


# --------------------------------------------------------------------------- #
# A downgrade after a tidy
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("tag", OLD_TAGS)
def test_a_downgrade_after_a_tidy_loses_nothing(tag, old_trees, home):
    """This version tidies: a clean folder by itself (no pin), a folder
    with a new file and its own .env.local by the person's Put it away
    (pinned, the .env.local kept aside). Then 0.24.2 runs on the home: it
    reads and writes the Recently closed store and makes its automatic Disk
    cleanup pass (mode auto, the most it does by itself). Back on this
    version, the pin and the kept copy are where they were, and Reopen
    rebuilds both folders: the clean one at its commit, the other with its
    new file and its .env.local."""
    if tag not in old_trees:
        pytest.skip("no tag %s in this checkout" % tag)
    from backend.web.core import finished_tidy as ft

    repo = _repo(home.parent / "repo")
    clean, work = _worktree(repo, home, "clean"), _worktree(repo, home, "work")
    (work / "notes.txt").write_text("three hours of notes\n")
    (work / ".env.local").write_text("API_KEY=mine\n")
    _store([_entry(clean, repo, "c"), _entry(work, repo, "w")])
    assert ft.tidy(_stored("c"), _nothing_runs())["ok"]
    assert ft.tidy(_stored("w"), _nothing_runs(), person=True)["ok"]
    assert not clean.exists() and not work.exists()
    # 1.0: both folders moved whole into the holding folder (home/held).
    from backend.web.core import holding

    assert Path(holding.root()) == home / "held"
    pins = _refs(repo)
    held = {r["path"]: Path(r["folder"]) for r in holding.held()}
    copies = {p: _digest(f) for p, f in held.items()}
    assert sorted(held) == sorted([str(clean), str(work)]) and all(copies.values())

    out = _run(
        old_trees[tag],
        home,
        """
import json
from backend.web.core import recently_closed as rc, worktree_gc_driver as d
rc._save_recently_closed(rc._load_recently_closed())
d.settings = lambda: {"mode": "auto", "after_days": 0}
print(json.dumps(d.pass_once(None)))
""",
    )
    assert "error" not in out, out

    assert _refs(repo) == pins, "%s moved or dropped a pin" % tag
    assert {p: _digest(f) for p, f in held.items()} == copies, (
        "%s touched the holding folder" % tag
    )
    assert ft.bring_back(_stored("c"), prepare=False) is True
    assert (clean / "clean.txt").read_text() == "clean\n"
    assert ft.bring_back(_stored("w"), prepare=False) is True
    assert (work / "notes.txt").read_text() == "three hours of notes\n"
    assert (work / ".env.local").read_text() == "API_KEY=mine\n"


# --------------------------------------------------------------------------- #
# Two servers on one home
# --------------------------------------------------------------------------- #
def test_two_servers_on_one_home_remove_each_folder_once(home):
    """Two server processes of this version start the tidy pass on the same
    home at the same moment. Each clean folder goes once (one removal in
    removals.log, one "held" mark, never a "going" left behind), each folder
    with work stays as it was, and neither process fails."""
    from backend.web.core import finished_tidy as ft

    repo = _repo(home.parent / "repo")
    clean = [_worktree(repo, home, "clean%d" % i) for i in range(3)]
    work = [_worktree(repo, home, "work%d" % i) for i in range(3)]
    for wt in work:
        (wt / "a.txt").write_text("an edit in %s\n" % wt.name)
    entries = [_entry(wt, repo, wt.name.split("_")[0]) for wt in clean + work]
    _store(entries)
    go = home.parent / "go"
    code = """
import json, os, time
from backend.web.core import finished_tidy as ft, recently_closed as rc, worktree_gc as gc
u = gc.Usage(); u.procs = lambda p: ""
while not os.path.exists(%r):
    time.sleep(0.005)
r = ft.pass_once(rc._load_recently_closed(), u)
print(json.dumps({"tidied": r["tidied"], "kept": r["kept"]}))
""" % str(go)
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            env=_env(home, ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(2)
    ]
    time.sleep(1.0)  # both imported and waiting
    go.write_text("")
    results = []
    for p in procs:
        out, err = p.communicate(timeout=300)
        assert p.returncode == 0, err[-3000:]
        results.append(json.loads(out.strip().splitlines()[-1]))

    tidied = [t for r in results for t in r["tidied"]]
    assert sorted(tidied) == sorted(str(wt) for wt in clean), results
    for wt in clean:
        assert not wt.exists()
        assert (ft.tidied(_stored(wt.name.split("_")[0])) or {}).get("state") == "held"
    for wt in work:
        assert (wt / "a.txt").read_text() == "an edit in %s\n" % wt.name
        assert ft.tidied(_stored(wt.name.split("_")[0])) is None
    log = (home / "logs" / "removals.log").read_text()
    for wt in clean:
        assert (
            sum(
                1 for line in log.splitlines() if str(wt) in line and "worktree" in line
            )
            == 1
        ), log
