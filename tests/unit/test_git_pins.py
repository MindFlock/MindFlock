"""Judge 17, Z1(a): every git MindFlock runs has the settings of
``backend.gitutil.SAFE_CONFIG`` pinned, so the person's own git config never
changes what a MindFlock call overwrites or drops.

* the scan: no git subprocess in ``backend/`` bypasses the pinned runners;
* the prune flags (``gitutil.pin_argv``): a remote's own
  ``remote.<name>.prune`` / ``pruneTags`` outrank anything an env can pin
  without inventing that remote, so every fetch and pull says
  ``--no-prune``; the scan checks every git argv goes through it;
* each runner, run for real against a person's config that sets the
  dangerous values, reads the pinned ones.
"""

from __future__ import annotations

import ast
import asyncio
import os
import pathlib
import shutil
import subprocess

import pytest

from backend import gitutil

ROOT = pathlib.Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")

#: Callees that pin by themselves, anywhere in backend/.
RUNNERS = {
    "gitutil.git",
    "_gitutil.git",
    "gitutil.git_out",
    "_gitutil.git_out",
    "gitutil.guarded",
    "_gitutil.guarded",
    "guarded",
    "run_capped",
    "_run_capped",
    "_proc.run_capped",
    "proc.run_capped",
    "srv._run_capped",
    "_server()._run_capped",
    "run_capture",
    "run_network_git",
    "_snap._git_run",
    "_git_run",
}

#: Runners local to one module (a bare ``_run`` means something else in
#: each): each pins (checked for real below).
LOCAL_RUNNERS = {
    "backend/session/provisioned.py": {"_run"},
    "backend/ticket_ingestion/pr_provisioner.py": {
        "_run",
        "_run_network",
        "_prov._run",
    },
    "backend/ticket_ingestion/cache_refresher.py": {"self._check_run", "self._run"},
    "backend/ticket_ingestion/provisioner.py": {"_run", "_run_network"},
    "backend/doctor.py": {"_run"},
    "backend/web/core/dev_update.py": {"_run"},
    "backend/web/core/git_ops.py": {"_run_git"},
}

#: Calls that take a ``"git"`` first argument and run nothing.
NOT_RUNS = {
    ("backend/doctor.py", "Check"),  # a report row named "git"
    ("backend/web/addons/connections.py", "_system_row"),  # a row named "git"
    ("backend/web/addons/workflow/recorder.py", "attempts.append"),  # builds argv
}

#: Modules left out, each with why the person's config can't matter.
EXEMPT = {
    # Embedded in the agent CLI's own hook (it runs in the person's agent,
    # not MindFlock's server, under any system python3): read-only probes
    # (rev-parse, merge-base --is-ancestor, rev-list) with
    # --no-optional-locks, which no setting turns into a write.
    "backend/providers/_tool_hook_src.py",
    # The peer shared folder runs git with GIT_CONFIG_GLOBAL=/dev/null,
    # GIT_CONFIG_NOSYSTEM=1 and its own HOME (share._base_env): the person's
    # config is never read; its repository config is MindFlock's own.
    "backend/peer/share.py",
    # The runner itself.
    "backend/gitutil.py",
}


def _is_git(node, names) -> bool:
    if isinstance(node, (ast.List, ast.Tuple)):
        return (
            bool(node.elts)
            and isinstance(node.elts[0], ast.Constant)
            and node.elts[0].value == "git"
        )
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _is_git(node.left, names)
    if isinstance(node, ast.Name):
        return node.id in names
    if isinstance(node, ast.Starred):
        return _is_git(node.value, names)
    if _pinned_argv(node):
        return _is_git(node.args[0], names)
    return False


def _pinned_argv(node) -> bool:
    """``…pin_argv(<argv>)``: the argv every direct git spawn wraps."""
    return (
        isinstance(node, ast.Call)
        and bool(node.args)
        and ast.unparse(node.func).split(".")[-1] == "pin_argv"
    )


def _literal(node) -> bool:
    """A git argv written out whole: its subcommand is visible."""
    if isinstance(node, ast.BinOp):
        return _literal(node.left) and _literal(node.right)
    return isinstance(node, (ast.List, ast.Tuple)) and not any(
        isinstance(e, ast.Starred) for e in node.elts
    )


def _words(node) -> list:
    if isinstance(node, ast.BinOp):
        return _words(node.left) + _words(node.right)
    if isinstance(node, (ast.List, ast.Tuple)):
        return [e.value for e in node.elts if isinstance(e, ast.Constant)]
    return []


def _scopes(tree):
    yield tree
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            yield n


def _own(scope):
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        n = stack.pop()
        yield n
        if isinstance(
            n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
        ):
            continue
        stack.extend(ast.iter_child_nodes(n))


def _targets(t):
    for tt in t.elts if isinstance(t, (ast.Tuple, ast.List)) else [t]:
        if isinstance(tt, ast.Name):
            yield tt.id


def bypasses(root: pathlib.Path = ROOT, prune: bool = False) -> list:
    """Each git subprocess in ``backend/`` that is neither a pinned runner
    nor given ``env=…safe_env(…)`` → ``["path:line callee"]``. With
    ``prune``: instead each direct one (not a runner, which pins by itself)
    whose argv is not wrapped in ``pin_argv`` and either is built (its
    subcommand can't be seen) or is a fetch or pull."""
    bad = []
    for p in sorted((root / "backend").rglob("*.py")):
        rel = p.relative_to(root).as_posix()
        if rel in EXEMPT:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        local = LOCAL_RUNNERS.get(rel, set())
        for sc in _scopes(tree):
            nodes = list(_own(sc))
            names: set = set()
            safe: set = set()
            for _ in range(3):  # argv built in steps
                for n in nodes:
                    if isinstance(n, ast.Assign):
                        txt = ast.unparse(n.value)
                        for t in n.targets:
                            for name in _targets(t):
                                if _is_git(n.value, names):
                                    names.add(name)
                                if "safe_env" in txt or "guarded(" in txt:
                                    safe.add(name)
                    elif isinstance(n, ast.AugAssign) and isinstance(
                        n.target, ast.Name
                    ):
                        if _is_git(n.value, names):
                            names.add(n.target.id)
            for n in nodes:
                if not isinstance(n, ast.Call) or not n.args:
                    continue
                callee = ast.unparse(n.func)
                if callee.split(".")[-1] == "pin_argv":
                    continue  # builds an argv, runs nothing
                a0 = n.args[0]
                git = _is_git(a0, names) or (
                    isinstance(a0, ast.Constant)
                    and a0.value == "git"
                    and len(n.args) > 1
                )
                if not git or callee in RUNNERS or callee in local:
                    continue
                if (rel, callee) in NOT_RUNS:
                    continue
                if prune:
                    if _pinned_argv(a0) or (isinstance(a0, ast.Name) and a0.id in safe):
                        continue  # pin_argv, or guarded() (which applies it)
                    if isinstance(a0, ast.Constant):  # exec("git", *args)
                        built = any(isinstance(x, ast.Starred) for x in n.args)
                        words = [x.value for x in n.args if isinstance(x, ast.Constant)]
                    else:
                        built = not _literal(a0)
                        words = _words(a0)
                    if built or "fetch" in words or "pull" in words:
                        bad.append("%s:%d %s" % (rel, n.lineno, callee))
                    continue
                env = [k.value for k in n.keywords if k.arg == "env"]
                if env and (
                    "safe_env" in ast.unparse(env[0])
                    or (isinstance(env[0], ast.Name) and env[0].id in safe)
                ):
                    continue
                bad.append("%s:%d %s" % (rel, n.lineno, callee))
    return bad


def test_no_git_subprocess_bypasses_the_pins():
    assert bypasses() == []


def test_the_scan_finds_a_bypass(tmp_path):
    """The scan itself: an unpinned run, a built argv and a varargs run are
    found; a pinned one is not."""
    pkg = tmp_path / "backend"
    pkg.mkdir()
    (pkg / "m.py").write_text(
        "import subprocess, asyncio\n"
        "from backend import gitutil as _gitutil\n"
        "def a(d):\n"
        "    subprocess.run(['git', '-C', d, 'reset', '--hard'])\n"
        "def b(d):\n"
        "    argv = ['git', '-C', d]\n"
        "    argv += ['checkout', 'x']\n"
        "    subprocess.Popen(argv + ['-q'], env={})\n"
        "async def c():\n"
        "    await asyncio.create_subprocess_exec('git', 'fetch')\n"
        "def ok(d):\n"
        "    subprocess.run(['git', 'status'], env=_gitutil.safe_env())\n"
        "    e = _gitutil.safe_env()\n"
        "    subprocess.run(['git', 'status'], env=e)\n",
        encoding="utf-8",
    )
    got = bypasses(tmp_path)
    assert [g.split()[0] for g in got] == [
        "backend/m.py:4",
        "backend/m.py:8",
        "backend/m.py:10",
    ]


def test_no_fetch_or_pull_skips_the_prune_flags():
    assert bypasses(prune=True) == []


def test_the_prune_scan_finds_an_unpinned_fetch(tmp_path):
    pkg = tmp_path / "backend"
    pkg.mkdir()
    (pkg / "m.py").write_text(
        "import subprocess\n"
        "from backend import gitutil as _gitutil\n"
        "def a(d):\n"
        "    subprocess.run(['git', '-C', d, 'fetch'], env=_gitutil.safe_env())\n"
        "def b(d, *args):\n"
        "    subprocess.run(['git', '-C', d, *args], env=_gitutil.safe_env())\n"
        "def ok(d, *args):\n"
        "    subprocess.run(['git', '-C', d, 'status'], env=_gitutil.safe_env())\n"
        "    subprocess.run(_gitutil.pin_argv(['git', '-C', d, *args]),\n"
        "                   env=_gitutil.safe_env())\n",
        encoding="utf-8",
    )
    assert [g.split()[0] for g in bypasses(tmp_path, prune=True)] == [
        "backend/m.py:4",
        "backend/m.py:6",
    ]
    assert bypasses(tmp_path) == []  # every one has the env


@pytest.mark.parametrize(
    "argv,want",
    [
        (["git", "fetch", "origin"], ["git", "fetch", "--no-prune", "origin"]),
        (
            ["git", "-C", "d", "-c", "a=b", "--no-pager", "fetch", "-q"],
            ["git", "-C", "d", "-c", "a=b", "--no-pager", "fetch", "--no-prune", "-q"],
        ),
        (["git", "pull", "--rebase"], ["git", "pull", "--no-prune", "--rebase"]),
        (
            ["git", "fetch", "--prune", "origin"],
            ["git", "fetch", "--no-prune-tags", "--prune", "origin"],
        ),
        (["git", "fetch", "-p", "-P"], ["git", "fetch", "-p", "-P"]),
        (["git", "-C", "fetch", "status"], ["git", "-C", "fetch", "status"]),
        (["git", "status"], ["git", "status"]),
        (["gh", "fetch"], ["gh", "fetch"]),
        ([], []),
    ],
)
def test_pin_argv(argv, want):
    assert gitutil.pin_argv(argv) == want
    assert gitutil.pin_argv(tuple(argv)) == want


def test_no_pin_names_a_remote(tmp_path):
    """A pinned ``remote.<name>.*`` key would make git list that remote in
    a repository without one (what broke carry.has_remote)."""
    assert not [k for k, _v, _w in gitutil.SAFE_CONFIG if k.startswith("remote.")]
    repo = tmp_path / "r"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    assert gitutil.git(["remote"], str(repo), timeout=20).stdout == ""


def test_safe_env_keeps_what_is_already_there():
    env = gitutil.safe_env(
        {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.name",
            "GIT_CONFIG_VALUE_0": "X",
            "GIT_CONFIG_PARAMETERS": "'color.ui=never'",
            "PATH": "/bin",
        }
    )
    assert env["GIT_CONFIG_KEY_0"] == "user.name"
    assert env["GIT_CONFIG_KEY_1"] == "submodule.recurse"
    assert env["GIT_CONFIG_VALUE_1"] == "false"
    assert env["GIT_CONFIG_COUNT"] == str(1 + len(gitutil.SAFE_CONFIG))
    assert env["GIT_CONFIG_PARAMETERS"].startswith("'color.ui=never' ")
    assert "'submodule.recurse=false'" in env["GIT_CONFIG_PARAMETERS"]
    assert env["PATH"] == "/bin"


def test_every_pin_has_a_reason():
    keys = [k for k, _v, _w in gitutil.SAFE_CONFIG]
    assert len(keys) == len(set(keys))
    assert all(w.strip() for _k, _v, w in gitutil.SAFE_CONFIG)
    assert "submodule.recurse" in keys


def test_docs_list_every_pin():
    doc = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    for key, value, _why in gitutil.SAFE_CONFIG:
        assert "`%s`" % key in doc and value in doc, key


# --------------------------------------------------------------------------
# For real: a person whose config sets every pinned key to its dangerous
# value; each runner must read the pinned one.
# --------------------------------------------------------------------------

DANGER = {
    "submodule.recurse": "true",
    "fetch.prune": "true",
    "remote.origin.prune": "true",
    "fetch.pruneTags": "true",
    "remote.origin.pruneTags": "true",
    "merge.autoStash": "true",
    "rebase.autoStash": "true",
    "pull.rebase": "true",
    "gc.auto": "1",
    "maintenance.auto": "true",
    "status.showUntrackedFiles": "no",
    "diff.ignoreSubmodules": "all",
}


@pytest.fixture
def person(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    for key in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "GIT_DIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    # A name to commit as: this empty home has none, and where the account
    # has no full name either (a Linux CI runner) git refuses to commit.
    for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        monkeypatch.setenv(k, "MindFlock test")
    for k in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        monkeypatch.setenv(k, "test@mindflock.invalid")
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    for k, v in DANGER.items():
        subprocess.run(["git", "config", "--global", k, v], check=True)
    # The repository's own config says it too (it outranks the global).
    subprocess.run(
        ["git", "-C", str(repo), "config", "submodule.recurse", "true"], check=True
    )
    return str(repo)


def _pinned(out: str) -> None:
    got = dict(line.split("=", 1) for line in out.strip().splitlines() if "=" in line)
    for key, value, _why in gitutil.SAFE_CONFIG:
        # ``config -l`` lists every value; the last one is what git uses.
        assert got.get(key.lower()) == value, (key, got.get(key.lower()))


def test_without_the_pins_the_person_config_is_read(person):
    """The control: the person's values do reach a plain git."""
    out = subprocess.run(
        ["git", "-C", person, "config", "--get", "submodule.recurse"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert out == "true"


def test_gitutil_git_pins(person):
    _pinned(gitutil.git(["config", "-l"], person, timeout=20).stdout)


def test_guarded_pins(person):
    argv, env = gitutil.guarded(["git", "-C", person, "config", "-l"])
    _pinned(subprocess.run(argv, env=env, capture_output=True, text=True).stdout)


def test_run_capped_pins(person):
    from backend.web.core import proc

    _pinned(
        proc.run_capped(
            ["git", "-C", person, "config", "-l"],
            timeout=20,
            capture_output=True,
            text=True,
        ).stdout
    )


def test_provisioned_run_pins(person):
    from backend.session import provisioned

    cp = provisioned._run("git", "-C", person, "config", "-l")
    _pinned(cp.stdout.decode())


def test_run_capture_pins(person):
    from backend.ticket_ingestion import _subprocess

    rc, out, _err = asyncio.run(
        _subprocess.run_capture("git", "-C", person, "config", "-l", timeout=20)
    )
    assert rc == 0
    _pinned(out.decode())


def test_run_network_git_pins(person):
    from backend.ticket_ingestion import clone_transport

    rc, out, _err = asyncio.run(
        clone_transport.run_network_git("git", "-C", person, "config", "-l", timeout=20)
    )
    assert rc == 0
    _pinned(out.decode())


def test_git_ops_run_git_pins(person):
    from backend.web.core import git_ops

    cp = git_ops._run_git(
        ["-C", person, "config", "-l"], capture_output=True, text=True
    )
    _pinned(cp.stdout)


def test_doctor_run_pins(person):
    from backend import doctor

    _rc, out = doctor._run(["git", "-C", person, "config", "-l"])
    _pinned(out)


def test_snapshot_git_run_pins(person):
    from backend.web.core import snapshot

    cp = snapshot._git_run(
        ["git", "-C", person, "config", "-l"], capture_output=True, text=True
    )
    _pinned(cp.stdout)


def test_a_mindflock_reset_leaves_a_dirty_submodule_alone(person, tmp_path):
    """What the pin is for: with the person's submodule.recurse=true, a
    MindFlock ``reset --hard`` / ``checkout`` doesn't reset the submodule's
    working tree (a plain git does: the control)."""
    lib = tmp_path / "lib"
    subprocess.run(["git", "init", "-q", str(lib)], check=True)
    (lib / "x.c").write_text("one\n")
    for args in (["add", "-A"], ["commit", "-qm", "lib"]):
        subprocess.run(["git", "-C", str(lib), *args], check=True)

    def mk(name):
        r = tmp_path / name
        subprocess.run(["git", "init", "-q", str(r)], check=True)
        (r / "a").write_text("a\n")
        subprocess.run(["git", "-C", str(r), "add", "a"], check=True)
        subprocess.run(["git", "-C", str(r), "commit", "-qm", "a"], check=True)
        subprocess.run(
            [
                "git",
                "-c",
                "protocol.file.allow=always",
                "-C",
                str(r),
                "submodule",
                "add",
                "-q",
                str(lib),
                "sub",
            ],
            check=True,
        )
        subprocess.run(["git", "-C", str(r), "commit", "-qm", "sub"], check=True)
        (r / "sub" / "x.c").write_text("my fix\n")
        return r

    mine = mk("mine")
    gitutil.git(["reset", "-q", "--hard", "HEAD"], str(mine), timeout=30)
    assert (mine / "sub" / "x.c").read_text() == "my fix\n"

    plain = mk("plain")
    subprocess.run(["git", "-C", str(plain), "reset", "-q", "--hard", "HEAD"])
    assert (plain / "sub" / "x.c").read_text() == "one\n"


# --------------------------------------------------------------------------
# Prune: the person's fetch.prune / pruneTags and origin's own
# remote.origin.prune / pruneTags are all true; a fetch through each runner
# keeps the remote-tracking ref of a branch gone upstream and the local tag.
# --------------------------------------------------------------------------


@pytest.fixture
def gone(person, tmp_path):
    up = tmp_path / "up"
    subprocess.run(["git", "init", "-q", "-b", "main", str(up)], check=True)
    for args in (["commit", "-q", "--allow-empty", "-m", "a"], ["branch", "gone"]):
        subprocess.run(["git", "-C", str(up), *args], check=True)
    dn = tmp_path / "dn"
    subprocess.run(["git", "clone", "-q", str(up), str(dn)], check=True)
    for args in (
        ["tag", "mytag"],
        ["config", "remote.origin.prune", "true"],
        ["config", "remote.origin.pruneTags", "true"],
    ):
        subprocess.run(["git", "-C", str(dn), *args], check=True)
    subprocess.run(["git", "-C", str(up), "branch", "-q", "-D", "gone"], check=True)
    return str(dn)


def _refs(repo: str) -> set:
    out = subprocess.run(
        ["git", "-C", repo, "for-each-ref", "--format=%(refname)"],
        capture_output=True,
        text=True,
    ).stdout
    return set(out.split())


KEPT = {"refs/remotes/origin/gone", "refs/tags/mytag"}


def test_a_plain_fetch_prunes_both(gone):
    """The control: the person's config makes a plain fetch drop both."""
    subprocess.run(["git", "-C", gone, "fetch", "-q", "origin"], check=True)
    assert not (_refs(gone) & KEPT)


def _fetch_via(name, repo):
    a = ["fetch", "-q", "origin"]
    if name == "gitutil.git":
        gitutil.git(a, repo, timeout=30)
    elif name == "guarded":
        argv, env = gitutil.guarded(["git", "-C", repo, *a])
        subprocess.run(argv, env=env, check=True)
    elif name == "run_capped":
        from backend.web.core import proc

        proc.run_capped(["git", "-C", repo, *a], timeout=30)
    elif name == "provisioned._run":
        from backend.session import provisioned

        provisioned._run("git", "-C", repo, *a)
    elif name == "run_capture":
        from backend.ticket_ingestion import _subprocess

        asyncio.run(_subprocess.run_capture("git", "-C", repo, *a, timeout=30))
    elif name == "run_network_git":
        from backend.ticket_ingestion import clone_transport

        asyncio.run(clone_transport.run_network_git("git", "-C", repo, *a, timeout=30))
    elif name == "git_ops._run_git":
        from backend.web.core import git_ops

        git_ops._run_git(["-C", repo, *a], capture_output=True)
    elif name == "doctor._run":
        from backend import doctor

        doctor._run(["git", "-C", repo, *a])
    elif name == "snapshot._git_run":
        from backend.web.core import snapshot

        snapshot._git_run(["git", "-C", repo, *a], capture_output=True)
    elif name == "dev_update._run":
        from backend.web.core import dev_update

        dev_update._run(["git", *a], repo, timeout=30)
    elif name == "flight_triggers._git":  # a module helper, pin_argv-wrapped
        from backend.web.core import flight_triggers

        flight_triggers._git(repo, *a)
    else:
        raise AssertionError(name)


@pytest.mark.parametrize(
    "name",
    [
        "gitutil.git",
        "guarded",
        "run_capped",
        "provisioned._run",
        "run_capture",
        "run_network_git",
        "git_ops._run_git",
        "doctor._run",
        "snapshot._git_run",
        "dev_update._run",
        "flight_triggers._git",
    ],
)
def test_a_mindflock_fetch_prunes_nothing(gone, name):
    _fetch_via(name, gone)
    assert KEPT <= _refs(gone), name


def test_a_fetch_that_prunes_on_purpose_keeps_the_tags(gone):
    """worktree_git's ``fetch --prune``: its remote-tracking ref goes (what
    it is for), the person's tag stays."""
    from backend.session.git import worktree_git

    worktree_git.fetch_branches(gone)
    refs = _refs(gone)
    assert "refs/tags/mytag" in refs
    assert "refs/remotes/origin/gone" not in refs
