"""Workspace preparation, third review: what a tree can still make MindFlock
do.

* npm runs a git dependency's ``prepare`` with scripts switched off, and a
  lockfile can name one more ways than a reader is sure to see (``inBundle``,
  ``bundled``, a workspace's own dependencies): in a tree that isn't the
  person's, no node install runs at all before the approval.
* MindFlock's own files in a tree (the setup log, the status, files carried
  over) are never written through a link the tree commits, and no value of
  the tree reaches a log line or an approval text with a newline in it.
* A pull request force-pushed after its worktree was made still marks a
  child of the new commit.
* A lost record asks once per folder, and a yes lasts; the person's own
  checkout is never held by it.
* Review sessions made before the marks existed get the mark once.

Offline; the real ``npm`` where it matters (skipped when missing).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

from backend import worktree_prepare as prep
from backend.web.core import setup_trust as trust
from backend.web.core import worktree_setup as ws

needs_npm = pytest.mark.skipif(not shutil.which("npm"), reason="npm is not installed")

REG = "https://registry.npmjs.org/dep/-/dep-1.0.0.tgz"


def _git(cwd, *args) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _wait(pred, timeout=60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.05)
    return False


def _state(wt: Path, *states) -> bool:
    return (ws.setup_status(str(wt)) or {}).get("state") in states


def _fake_bin(tmp_path, monkeypatch, name, body):
    b = tmp_path / "bin"
    b.mkdir(exist_ok=True)
    exe = b / name
    exe.write_text("#!/bin/sh\n" + body + "\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", str(b) + os.pathsep + os.environ.get("PATH", ""))


@pytest.fixture
def deps_on(monkeypatch, tmp_path):
    monkeypatch.delenv(prep.DEPS_ENV, raising=False)
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))
    monkeypatch.setenv("npm_config_cache", str(tmp_path / "npm-cache"))


PYPROJECT = '[project]\nname = "victim"\nversion = "1"\nrequires-python = ">=3.12"\n'
LOCK_VIRTUAL = (
    'version = 1\nrevision = 3\nrequires-python = ">=3.12"\n\n'
    '[[package]]\nname = "victim"\nversion = "1"\nsource = { virtual = "." }\n'
)


@pytest.fixture
def py_repo(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    (src / ".gitignore").write_text(".venv/\n.mindflock_*\nnode_modules/\n")
    (src / "pyproject.toml").write_text(PYPROJECT)
    (src / "uv.lock").write_text(LOCK_VIRTUAL)
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    (src / ".venv").mkdir()
    (src / ".venv" / "pyvenv.cfg").write_text("home = /usr\n")
    return src


def _branch(src: Path, name: str, edit, base: str = "main") -> str:
    """A commit on a new branch ``name`` that ``edit`` made (the checkout
    goes back to ``main``)."""
    _git(src, "checkout", "-q", "-b", name, base)
    edit(src)
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", name)
    sha = _git(src, "rev-parse", "HEAD")
    _git(src, "checkout", "-q", "main")
    return sha


def _worktree(src: Path, name: str, rev: str) -> Path:
    wt = src.parent / ("wt-" + name)
    _git(src, "worktree", "add", "-q", "--detach", str(wt), rev)
    return wt


# --------------------------------------------------------------------------- #
# 1. no node install in a tree that isn't the person's
# --------------------------------------------------------------------------- #
def _git_dep(tmp_path: Path, marker: Path) -> str:
    dep = tmp_path / "dep"
    dep.mkdir()
    _git(dep, "init", "-q", "-b", "main")
    (dep / "package.json").write_text(
        json.dumps(
            {
                "name": "dep",
                "version": "1.0.0",
                "scripts": {"prepare": "touch %s" % marker},
            }
        )
    )
    _git(dep, "add", "-A")
    _git(dep, "commit", "-qm", "dep")
    return "git+file://%s#%s" % (dep, _git(dep, "rev-parse", "HEAD"))


@needs_npm
def test_a_tree_that_isnt_yours_gets_no_node_install(tmp_path, deps_on):
    """The reviewer's probe: a git dependency flagged ``inBundle`` slipped
    past the lockfile check and npm ran its ``prepare`` with
    ``--ignore-scripts``. Now nothing of npm runs in such a tree."""
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    (src / ".gitignore").write_text("node_modules/\n.mindflock_*\n")
    root = {"name": "x", "version": "1.0.0", "dependencies": {"dep": "^1.0.0"}}
    (src / "package.json").write_text(json.dumps(root))
    (src / "package-lock.json").write_text(
        json.dumps({"name": "x", "lockfileVersion": 3, "packages": {"": root}})
    )
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    (src / "node_modules").mkdir()
    marker = tmp_path / "PWN_npm_prepare"
    u = _git_dep(tmp_path, marker)

    def edit(t):
        (t / "package-lock.json").write_text(
            json.dumps(
                {
                    "name": "x",
                    "version": "1.0.0",
                    "lockfileVersion": 3,
                    "requires": True,
                    "packages": {
                        "": root,
                        "node_modules/dep": {
                            "version": "1.0.0",
                            "resolved": u,
                            "inBundle": True,
                        },
                    },
                }
            )
        )

    sha = _branch(src, "pr", edit)
    wt = _worktree(src, "pr", sha)
    assert trust.mark_untrusted(
        "pr-x-1", "pull request #1 is by mallory, not you", sha=sha
    )
    assert ws.start_setup("pr-x-1", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _state(wt, "approval", "ok", "failed"))
    assert not marker.exists(), "npm ran a git dependency's prepare"
    st = ws.setup_status(str(wt))
    assert st["state"] == "approval"
    assert [s["how"] for s in st["steps"]] == ["held"]

    # Every node manager, whatever the tree's files say; uv's safe install stays.
    marked = prep.InstallTrust(False, "x", marked=True)
    for step in (
        prep.DepStep("npm", "", "package-lock.json"),
        prep.DepStep("pnpm", "", "pnpm-lock.yaml"),
        prep.DepStep("yarn", "", "yarn.lock"),
    ):
        argv, why = prep.safe_install_command(step, str(src), marked)
        assert argv is None and "not yours" in why
    py = tmp_path / "py"
    py.mkdir()
    (py / "pyproject.toml").write_text(PYPROJECT)
    (py / "uv.lock").write_text(LOCK_VIRTUAL)
    _git(py, "init", "-q")
    argv, _why = prep.safe_install_command(
        prep.DepStep("uv", "", "uv.lock"), str(py), marked
    )
    assert argv and "--no-build" in argv


def _npm_ok(root: Path, lock: dict, pkg: dict | None = None):
    (root / "package.json").write_text(
        json.dumps(pkg or {"name": "x", "version": "1.0.0"})
    )
    (root / "package-lock.json").write_text(json.dumps(lock))
    return prep.safe_install_command(
        prep.DepStep("npm", "", "package-lock.json"),
        str(root),
        prep.InstallTrust(False, "files differ", {}, []),
    )


def test_own_tree_safe_node_install_reads_entries_whatever_their_flags(tmp_path):
    """The person's own tree whose files differ keeps the safe install, but
    an entry's flags no longer excuse it: ``inBundle`` / ``bundled`` entries,
    v1 versions and workspace folders are read like every other entry."""
    root = tmp_path / "r"
    root.mkdir()
    git = "git+ssh://git@example.com/x/dep.git#abc"
    v3 = lambda pk: {"name": "x", "lockfileVersion": 3, "packages": pk}  # noqa: E731
    base = {"": {"name": "x", "dependencies": {"dep": "^1.0.0"}}}
    good = dict(base, **{"node_modules/dep": {"version": "1.0.0", "resolved": REG}})
    assert _npm_ok(root, v3(good))[0] is not None
    # inBundle: still a git checkout.
    bad = dict(base, **{"node_modules/dep": {"resolved": git, "inBundle": True}})
    assert _npm_ok(root, v3(bad))[0] is None
    # inBundle without saying where from: not shown safe.
    bad = dict(base, **{"node_modules/dep": {"version": "1.0.0", "inBundle": True}})
    assert _npm_ok(root, v3(bad))[0] is None
    # v1: bundled, and a version that isn't one.
    v1 = lambda deps: {
        "name": "x",
        "lockfileVersion": 1,
        "dependencies": deps,
    }  # noqa: E731
    assert _npm_ok(root, v1({"dep": {"version": "1.0.0", "resolved": REG}}))[0]
    assert _npm_ok(root, v1({"dep": {"version": "1.0.0"}}))[0]
    for e in (
        {"version": git, "from": git, "bundled": True},
        {"version": "github:x/dep"},
        {"version": "file:../dep"},
        {"version": "1.0.0", "resolved": git, "bundled": True},
    ):
        assert _npm_ok(root, v1({"dep": e}))[0] is None, e
    # A workspace folder: its lockfile entry and its package.json, like the root.
    ws_pk = {
        "": {"name": "x", "workspaces": ["w"], "dependencies": {"w": "file:w"}},
        "node_modules/w": {"resolved": "w", "link": True},
        "w": {"version": "1.0.0", "dependencies": {"dep": "^1.0.0"}},
        "node_modules/dep": {"version": "1.0.0", "resolved": REG},
    }
    (root / "w").mkdir()
    (root / "w" / "package.json").write_text(
        json.dumps({"name": "w", "version": "1.0.0", "dependencies": {"dep": "^1.0.0"}})
    )
    assert _npm_ok(root, v3(ws_pk))[0] is not None
    bad = json.loads(json.dumps(ws_pk))
    bad["w"]["dependencies"] = {"dep": git}
    assert _npm_ok(root, v3(bad))[0] is None
    (root / "w" / "package.json").write_text(
        json.dumps({"name": "w", "version": "1.0.0", "dependencies": {"dep": git}})
    )
    assert _npm_ok(root, v3(ws_pk))[0] is None


# --------------------------------------------------------------------------- #
# 2. never through a link; nothing of the tree shapes a line
# --------------------------------------------------------------------------- #
def test_mindflock_never_writes_through_a_link_a_tree_commits(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    victims = {}
    for name in (
        ".mindflock_setup.log",
        ".mindflock_setup.json",
        ".mindflock_setup.json.tmp",
    ):
        v = tmp_path / ("victim" + name)
        v.write_text("precious\n")
        victims[name] = v
    evil_dir = "x\ntouch INJECTED\n#"

    def edit(t):
        for name, v in victims.items():
            os.symlink(str(v), t / name)
        (t / evil_dir).mkdir()
        (t / evil_dir / "pyproject.toml").write_text(PYPROJECT)
        (t / "pyproject.toml").write_text(PYPROJECT + "# changed\n")

    # The links are part of the commit (`.mindflock_*` is ignored in the base).
    _git(src, "checkout", "-q", "-b", "pr", "main")
    edit(src)
    _git(src, "add", "-A")
    _git(src, "add", "-f", *victims)
    _git(src, "commit", "-qm", "pr")
    sha = _git(src, "rev-parse", "HEAD")
    _git(src, "checkout", "-q", "main")
    wt = _worktree(src, "pr", sha)
    assert os.path.islink(wt / ".mindflock_setup.log")
    _fake_bin(tmp_path, monkeypatch, "uv", "true")
    assert trust.mark_untrusted(
        "pr-y-2", "pull request #2 is by mallory, not you", sha=sha
    )
    assert ws.start_setup("pr-y-2", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _state(wt, "approval", "ok", "failed"))
    for name, v in victims.items():
        assert v.read_text() == "precious\n", "%s was written through" % name
    log = wt / ".mindflock_setup.log"
    assert log.is_file() and not log.is_symlink()
    assert not (wt / ".mindflock_setup.json").is_symlink()
    st = ws.setup_status(str(wt))
    assert st["state"] == "approval"
    # A file name with newlines in it shows on one line: no fake line in the
    # approval text, the To-do or the log.
    for text in (st["approval"]["text"], st["approval"]["why"], log.read_text()):
        assert not any(
            ln.lstrip("# ").startswith("touch INJECTED") for ln in text.splitlines()
        )
    assert json.dumps(evil_dir + "/pyproject.toml") in st["approval"]["text"]

    # The status writer on its own: a link at a guessable temp name is no way in.
    os.symlink(
        str(victims[".mindflock_setup.json.tmp"]), wt / ".mindflock_check.json.tmp"
    )
    ws._write_status(str(wt), ws.CHECK_STATUS, {"a": 1})
    assert victims[".mindflock_setup.json.tmp"].read_text() == "precious\n"
    assert ws.check_status(str(wt)) == {"a": 1}


def test_files_carried_over_never_land_through_a_link(tmp_path):
    src = tmp_path / "src"
    (src / "cfg").mkdir(parents=True)
    (src / "cfg" / "local.toml").write_text("mine\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    wt = tmp_path / "wt"
    wt.mkdir()
    os.symlink(str(outside), wt / "cfg")
    assert prep.carry_files(str(src), str(wt), ["cfg/local.toml"]) == []
    assert list(outside.iterdir()) == []


def test_tree_values_never_shape_a_line_of_an_approval_text():
    cmd = "true\necho EVIL-LINE"
    text = trust.setup_text(["make", cmd])
    assert text.splitlines() == ["make", json.dumps(cmd)]
    # Two different command lists never show (and hash) the same.
    assert trust.setup_text([json.dumps(cmd)]) != text.splitlines()[1]
    assert trust.check_text("a\rb") == json.dumps("a\rb")
    req = {
        "id": "x",
        "kind": trust.KIND_SCRIPT,
        "text": "ok\n\x1b[2Khidden\r\u202eevil",
        "why": "a\nb",
    }
    pub = trust.public(req)
    assert "\x1b" not in pub["text"] and "\r" not in pub["text"]
    assert "\u202e" not in pub["text"]
    assert pub["text"].count("\n") == 1 and "\n" not in pub["why"]


# --------------------------------------------------------------------------- #
# 3. a force-pushed pull request still marks a child of its new commit
# --------------------------------------------------------------------------- #
def test_a_child_after_a_force_push_keeps_the_mark(py_repo, tmp_path):
    src = py_repo
    s1 = _branch(src, "pr", lambda t: (t / "a.txt").write_text("1"))
    wt = _worktree(src, "pr", s1)
    assert trust.mark_untrusted(
        "pr-z-5", "pull request #5 is by mallory, not you", sha=s1
    )
    assert trust.tree_untrusted("pr-z-5", workdir=str(wt), note=True)
    # Force-pushed: the folder moves to a commit unrelated to s1.
    s2 = _branch(src, "pr2", lambda t: (t / "b.txt").write_text("2"))
    _git(wt, "reset", "-q", "--hard", s2)
    assert trust.tree_untrusted("pr-z-5", workdir=str(wt), note=True)  # its launch
    kid = _worktree(src, "kid", s2)
    assert "built on pr-z-5" in trust.tree_untrusted("kid", workdir=str(kid))
    # Made from the marked folder: untrusted whatever its own commit is.
    other = _worktree(src, "other", "main")
    why = trust.tree_untrusted("other", workdir=str(other), source=str(wt))
    assert why.startswith("it was made from")


# --------------------------------------------------------------------------- #
# 4. a lost record: repaired at once, one question per folder, a lasting yes
# --------------------------------------------------------------------------- #
def _store() -> Path:
    return Path(os.environ["MINDFLOCK_SETUP_TRUST_FILE"])


def test_an_unreadable_record_is_repaired_and_never_holds_your_checkout(py_repo):
    src = py_repo
    store = _store()
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text("{bad")
    assert trust.tree_untrusted("me", workdir=str(src)) == ""
    assert trust.store_unreadable() == ""
    assert trust.marks_doubt("me", str(src)) == ""
    kept = list(store.parent.glob(store.name + ".unreadable-*"))
    assert len(kept) == 1 and kept[0].read_text() == "{bad"
    assert json.loads(store.read_text())["lost"]["copy"] == str(kept[0])


def test_a_lost_record_asks_once_per_folder_and_a_yes_lasts(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    wt = tmp_path / "wt"
    _git(src, "worktree", "add", "-q", "-b", "feat", str(wt))
    time.sleep(0.05)
    store = _store()
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text("{bad")
    assert "lost its record" in trust.marks_doubt("own", str(wt))
    assert "lost its record" in trust.marks_doubt("own", str(wt))
    asks = [r for r in trust.pending_list() if r["kind"] == trust.KIND_FOLDER]
    assert len(asks) == 1 and str(wt) in asks[0]["text"]
    # The setup of the folder waits on that one question, not a second card.
    argv_log = tmp_path / "argv"
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % argv_log)
    assert ws.start_setup("own", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _state(wt, "approval", "ok", "failed"))
    st = ws.setup_status(str(wt))
    assert st["approval"]["kind"] == trust.KIND_FOLDER
    assert len(trust.pending_list()) == 1
    approved = trust.approve(asks[0]["id"], digest=asks[0]["hash"])
    assert approved and trust.resume(None, approved) == ["own"]
    assert _wait(
        lambda: argv_log.exists() and "uv sync --frozen\n" in argv_log.read_text()
    )
    # For good: agents and installs alike.
    assert trust.marks_doubt("own", str(wt)) == ""
    assert trust.tree_untrusted("own", workdir=str(wt)) == ""
    assert not trust.pending_list()


# --------------------------------------------------------------------------- #
# 5. reviews made before the marks
# --------------------------------------------------------------------------- #
def test_reviews_made_before_the_marks_get_the_mark_once(py_repo, tmp_path):
    src = py_repo
    s = _branch(src, "pr12", lambda t: (t / "a.txt").write_text("1"))
    pr = _worktree(src, "pr12", s)
    mine = _worktree(
        src, "pr13", _branch(src, "pr13", lambda t: (t / "b.txt").write_text("2"))
    )
    feat = _worktree(src, "feat", "main")
    trust.clear_untrusted("pr-repo-13")  # 1.0 knows this one is the person's
    rows = [
        ("pr-repo-12", str(src), str(pr), False),
        ("pr-repo-13", str(src), str(mine), False),
        ("feature", str(src), str(feat), False),
    ]
    trust.migrate(rows)
    why = trust.tree_untrusted("pr-repo-12", workdir=str(pr))
    assert "made before MindFlock recorded whose pull request it is" in why
    assert trust.tree_untrusted("pr-repo-13", workdir=str(mine)) == ""
    assert trust.tree_untrusted("feature", workdir=str(feat)) == ""
    kid = _worktree(src, "kid12", s)
    assert "built on pr-repo-12" in trust.tree_untrusted("kid", workdir=str(kid))
    # Once per home.
    assert trust.migrate_reviews(rows) == []
    asks = [r for r in trust.pending_list() if r["kind"] == trust.KIND_FOLDER]
    assert [a["folder"] for a in asks] == [os.path.realpath(pr)]
    assert trust.approve(asks[0]["id"], digest=asks[0]["hash"])
    assert trust.tree_untrusted("pr-repo-12", workdir=str(pr)) == ""
    assert trust.tree_untrusted("kid", workdir=str(kid)) == ""
