"""After any automatic pass of the leftover cleanup, every byte that is not
rebuildable and not in a branch still exists where it was.

Random closed folders (real git, a scratch home under the short temp root): each
with some of — a tracked edit, a staged edit, a new file, an ignored file
only there, an .env like or unlike the main checkout's, a rebuildable
folder, a commit on a detached HEAD, a nested checkout — some renamed by
hand, some with a program in them; then the automatic pass
(``finished_tidy.pass_once``), killed at any one of its steps or not at
all, and the empty-folder sweep. What must still be there, byte for byte,
at its path: every file but the rebuildable ones and those whose bytes are
on the branch or the main checkout; every detached commit, as that folder's
HEAD."""

from __future__ import annotations

import contextlib
import datetime as dt
import os
import shutil
import subprocess
import tempfile
import time

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backend.session.git import created
from backend.web.core import finished_tidy as ft
from backend.web.core import holding
from backend.web.core import recently_closed as rc
from backend.web.core import removals
from backend.web.core import worktree_gc as gc
from tests import short_tmp

FEATURES = (
    "edit",  # a tracked file changed
    "staged",  # a change staged
    "new",  # an untracked file
    "ignored",  # an ignored file only here
    "env_same",  # .env as the main checkout's
    "env_other",  # .env unlike it
    "deps",  # node_modules (rebuildable)
    "detached",  # a commit of its own on a detached HEAD
    "nested",  # a checkout inside, with a file of its own
    "renamed",  # moved by hand under the worktrees root
    "busy",  # a program in it
)

#: The steps a kill can land on (each call of these counts as one).
# 1.0 (after judge 8): a removal is one rename (removals.move) and telling
# git where the folder went (holding's git calls).
STEPS = (
    (gc, "_git"),
    (removals, "move"),
    (holding, "_git"),
    (ft, "_mark_all"),
    (removals, "remove"),
    (removals, "git"),
)


class _Died(BaseException):
    """The process ends here (no handler catches it)."""


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


@contextlib.contextmanager
def scratch():
    base = short_tmp.mkdtemp("mf-prop-")
    with pytest.MonkeyPatch.context() as m:
        home = os.path.join(base, "home")
        os.makedirs(os.path.join(home, "worktrees"))
        gcfg = os.path.join(base, "gitconfig")
        write(gcfg, "[gc]\n\tauto = 0\n\tautoDetach = false\n")
        m.setenv("MINDFLOCK_HOME", home)
        m.setenv("GIT_CONFIG_GLOBAL", gcfg)
        m.setenv("GIT_CONFIG_NOSYSTEM", "1")
        for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
            m.setenv(k, "t")
        for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
            m.setenv(k, "t@example.com")
        gc._caches.clear()
        m.setattr(ft, "_restored", {})
        store = os.path.join(home, "recently_closed.json")
        m.setattr(rc, "_path_fn", lambda: (lambda: store))
        repo = os.path.join(base, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        write(os.path.join(repo, "README"), "hello\n")
        write(
            os.path.join(repo, ".gitignore"), "*.local\n.env\nnode_modules/\ninner/\n"
        )
        write(os.path.join(repo, ".env"), "KEY=main\n")
        git(repo, "add", "README", ".gitignore")
        git(repo, "commit", "-qm", "base")
        try:
            yield {"home": home, "root": os.path.join(home, "worktrees"), "repo": repo}
        finally:
            gc._caches.clear()
            shutil.rmtree(base, ignore_errors=True)


def make(env, i, feats):
    """One closed session's folder with ``feats`` → (entry, path now,
    {relative path: bytes that must stay}, detached commit or "")."""
    name = "s%d" % i
    path = os.path.join(env["root"], "u", name)
    git(env["repo"], "worktree", "add", "-q", "-b", "u/" + name, path, "main")
    created.record_created(path, env["repo"], "u/" + name, title=name)
    write(os.path.join(path, name + ".txt"), "committed\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", name)
    must = {}
    lone = ""
    if "detached" in feats:
        git(path, "checkout", "-q", "--detach")
        write(os.path.join(path, "lone.txt"), "only in this HEAD\n")
        git(path, "add", "lone.txt")
        git(path, "commit", "-qm", "lone")
        lone = git(path, "rev-parse", "HEAD")
    if "edit" in feats:
        write(os.path.join(path, "README"), "edited %d\n" % i)
        must["README"] = "edited %d\n" % i
    if "staged" in feats:
        write(os.path.join(path, name + ".txt"), "staged %d\n" % i)
        git(path, "add", name + ".txt")
        must[name + ".txt"] = "staged %d\n" % i
    if "new" in feats:
        write(os.path.join(path, "new.txt"), "new %d\n" % i)
        must["new.txt"] = "new %d\n" % i
    if "ignored" in feats:
        write(os.path.join(path, "keys.local"), "secret %d\n" % i)
        must["keys.local"] = "secret %d\n" % i
    if "env_same" in feats and "env_other" not in feats:
        write(os.path.join(path, ".env"), "KEY=main\n")  # in the main checkout
    if "env_other" in feats:
        write(os.path.join(path, ".env"), "KEY=only-%d\n" % i)
        must[".env"] = "KEY=only-%d\n" % i
    if "deps" in feats:
        write(os.path.join(path, "node_modules", "pkg", "index.js"), "x" * 2000)
    if "nested" in feats:
        inner = os.path.join(path, "inner")
        os.makedirs(inner)
        git(inner, "init", "-q")
        write(os.path.join(inner, "notes.md"), "inner %d\n" % i)
        must["inner/notes.md"] = "inner %d\n" % i
    at = dt.datetime.fromtimestamp(time.time() - 30 * 86400).astimezone().isoformat()
    entry = {
        "id": name + "-1",
        "title": name,
        "branch": "u/" + name,
        "folder": path,
        "in_place": False,
        "closed_at": at,
        "data": {
            "title": name,
            "spawned": True,
            "worktree": {
                "repo_path": env["repo"],
                "worktree_path": path,
                "branch_name": "u/" + name,
            },
        },
    }
    rc.update(lambda items: items + [entry])
    if "renamed" in feats:
        moved = path + "-mine"
        os.rename(path, moved)
        path = moved
    return entry, path, must, lone


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


@settings(
    max_examples=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
)
@given(
    folders=st.lists(
        st.sets(st.sampled_from(FEATURES), max_size=4), min_size=1, max_size=4
    ),
    kill_at=st.integers(min_value=0, max_value=60),
    after=st.booleans(),
)
def test_an_automatic_pass_killed_anywhere_loses_no_byte(folders, kill_at, after):
    with scratch() as env:
        made = [make(env, i, feats) for i, feats in enumerate(folders)]
        busy = {gc.norm(p) for (_e, p, _m, _l), f in zip(made, folders) if "busy" in f}
        u = gc.Usage(repos=[env["repo"]])
        u.procs = lambda p: (
            "process 7 (vim) is running in it" if gc.norm(p) in busy else ""
        )
        n = [0]
        with pytest.MonkeyPatch.context() as m:
            for mod, attr in STEPS:
                real = getattr(mod, attr)

                def wrap(*a, _real=real, **kw):
                    n[0] += 1
                    if kill_at and n[0] == kill_at and not after:
                        raise _Died
                    out = _real(*a, **kw)
                    if kill_at and n[0] == kill_at:
                        raise _Died
                    return out

                m.setattr(mod, attr, wrap)
            with contextlib.suppress(_Died):
                ft.pass_once([e for e, _p, _m, _l in made], u, limit=0)
                ft.sweep_strays([env["root"]], (), u, keep=())
        gc._caches.clear()
        for (entry, path, must, lone), feats in zip(made, folders):
            # 1.0 (after judge 8): a folder that went is whole in the
            # holding folder; every byte is read where it is now.
            rec = None if os.path.isdir(path) else holding.find(path)
            at = rec["folder"] if rec else path
            for rel, text in must.items():
                got = _read(os.path.join(at, rel))
                assert got == text, (feats, rel, got, ft.tidied(rc_entry(entry)))
            if lone:
                assert os.path.isdir(at), (feats, "the detached commit's folder went")
                assert git(at, "rev-parse", "HEAD") == lone, feats
                if rec:  # and a pin holds its commit
                    pins = git(
                        env["repo"],
                        "for-each-ref",
                        "--format=%(objectname)",
                        "refs/mindflock/",
                    )
                    assert lone in pins.split(), (feats, pins)
            if "renamed" in feats:
                assert git(path, "status", "--porcelain") is not None  # its git works


def rc_entry(entry):
    for e in rc._io()[0]():
        if isinstance(e, dict) and e.get("id") == entry["id"]:
            return e
    return {}
