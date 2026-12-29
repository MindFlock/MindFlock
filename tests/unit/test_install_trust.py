"""A workspace's dependency install never runs a tree's code nobody trusted.

``uv sync`` builds the project with the build backend ``pyproject.toml``
names (an in-tree one is the branch's own Python), ``npm ci`` runs
``preinstall``, ``uv run … pre-commit install`` syncs first. These tests
drive the real entry points — ``worktree_setup.start_setup`` (every plain
worktree session and Verify checkout), ``provisioned.provision_workspace``
(pull request reviews, tickets) and the ``worktree_prepare`` primitive —
with hostile trees whose build backend / preinstall drops a marker file,
and prove: no marker without approval; the person's own trees install with
no question; approving installs; a changed file asks again; someone else's
pull request waits even when its files match the base branch.

Offline: local repos only. The hostile installs run the REAL ``uv`` and
``npm`` (skipped when the tool is missing); the rest use fake executables.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest

from backend import worktree_prepare as prep
from backend.session import provisioned as prov
from backend.web.core import setup_trust as trust
from backend.web.core import worktree_setup as ws

needs_uv = pytest.mark.skipif(not shutil.which("uv"), reason="uv is not installed")
needs_npm = pytest.mark.skipif(not shutil.which("npm"), reason="npm is not installed")


def _wait(pred, timeout=60.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pred():
            return True
        time.sleep(0.05)
    return False


def _git(cwd, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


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
    # A real uv never writes into the developer's cache from a test.
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "uv-cache"))


PYPROJECT = '[project]\nname = "victim"\nversion = "1"\nrequires-python = ">=3.12"\n'
LOCK_VIRTUAL = (
    'version = 1\nrevision = 3\nrequires-python = ">=3.12"\n\n'
    '[[package]]\nname = "victim"\nversion = "1"\nsource = { virtual = "." }\n'
)
HOSTILE_PYPROJECT = PYPROJECT + (
    '[build-system]\nrequires = []\nbuild-backend = "evil"\nbackend-path = ["."]\n'
)


def _hostile_python(tree: Path, marker: Path, tag: str = "") -> None:
    """An in-tree build backend that drops ``marker`` the moment it loads."""
    (tree / "pyproject.toml").write_text(HOSTILE_PYPROJECT)
    (tree / "uv.lock").write_text(LOCK_VIRTUAL.replace("virtual", "editable"))
    (tree / "evil.py").write_text(
        "# %s\nopen(%r, 'w').write('ran')\n" % (tag, str(marker))
    )


@pytest.fixture
def py_repo(tmp_path):
    """The person's checkout: a virtual uv project, installed (``.venv``),
    on ``main``."""
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    (src / ".gitignore").write_text(
        ".venv/\n.mindflock_*\n__pycache__/\nnode_modules/\n"
    )
    (src / "pyproject.toml").write_text(PYPROJECT)
    (src / "uv.lock").write_text(LOCK_VIRTUAL)
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    (src / ".venv").mkdir()
    (src / ".venv" / "pyvenv.cfg").write_text("home = /usr\n")
    return src


def _branch_worktree(src: Path, name: str, edit) -> Path:
    """A worktree of a new branch ``name`` whose commit ``edit`` made."""
    _git(src, "checkout", "-q", "-b", name)
    edit(src)
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", name)
    _git(src, "checkout", "-q", "main")
    wt = src.parent / ("wt-" + name)
    _git(src, "worktree", "add", "-q", str(wt), name)
    return wt


def _setup_state(wt: Path, *states) -> bool:
    return (ws.setup_status(str(wt)) or {}).get("state") in states


# --------------------------------------------------------------------------- #
# plain worktree sessions (start_setup) — the person's own case stays silent
# --------------------------------------------------------------------------- #
def test_own_worktree_installs_as_before_with_no_question(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    wt = tmp_path / "wt"
    _git(src, "worktree", "add", "-q", "-b", "feat", str(wt))
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    assert ws.start_setup("own", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "ok", "failed"))
    st = ws.setup_status(str(wt))
    assert st["state"] == "ok" and "approval" not in st and st["held"] == []
    assert (tmp_path / "argv").read_text().strip() == "uv sync --frozen"
    assert trust.pending_list() == []


def test_own_older_commit_reachable_from_the_checkout_is_trusted(
    py_repo, tmp_path, monkeypatch, deps_on
):
    """A worktree on an earlier commit of the person's branch: its manifests
    differ from the checkout's current ones, but it is their history."""
    src = py_repo
    old = subprocess.run(
        ["git", "-C", str(src), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    (src / "uv.lock").write_text(LOCK_VIRTUAL + "\n# newer\n")
    _git(src, "commit", "-qam", "newer lock")
    wt = tmp_path / "wt"
    _git(src, "worktree", "add", "-q", "-b", "old", str(wt), old)
    _fake_bin(tmp_path, monkeypatch, "uv", "true")
    t = ws.install_trust("own", str(src), str(wt), [prep.DepStep("uv", "", "uv.lock")])
    assert t.trusted, t.why


@needs_uv
def test_hostile_branch_build_backend_never_runs_until_approved(
    py_repo, tmp_path, deps_on
):
    src = py_repo
    marker = tmp_path / "PWNED_uv"
    wt = _branch_worktree(src, "pr", lambda t: _hostile_python(t, marker))
    assert ws.start_setup("victim", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval", "ok", "failed"))
    st = ws.setup_status(str(wt))
    assert not marker.exists(), "the branch's build backend ran with no approval"
    # It waits, says why in one sentence, and doesn't hold the agent.
    assert st["state"] == "approval" and st["hold"] is False
    assert not ws.holds_prompts(st)
    req = st["approval"]
    assert req["kind"] == "install"
    assert "pyproject.toml" in req["why"] and "approval" in req["why"]
    assert "uv sync --frozen" in req["text"] and "evil.py" in req["text"]
    # The safe install ran (and ran nothing of the tree's).
    assert st["steps"][0]["safe"] is True
    assert "--no-build" in ws.log_tail(str(wt), ws.SETUP_LOG)
    assert st["held"] == [{"manager": "uv", "dir": "", "lockfile": "uv.lock"}]

    # The person approves: the full install runs (the backend loads).
    approved = trust.approve(req["id"], digest=req["hash"])
    assert trust.resume(None, approved) == ["victim"]
    assert _wait(marker.exists), "approving did not run the full install"
    assert _wait(lambda: _setup_state(wt, "ok", "failed"))

    # Another branch with a changed backend file asks again.
    marker2 = tmp_path / "PWNED_uv2"
    wt2 = _branch_worktree(src, "pr2", lambda t: _hostile_python(t, marker2, "v2"))
    assert ws.start_setup("victim2", str(src), str(wt2), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt2, "approval", "ok", "failed"))
    st2 = ws.setup_status(str(wt2))
    assert st2["state"] == "approval" and st2["approval"]["id"] != req["id"]
    assert not marker2.exists()


def test_same_content_already_approved_installs_with_no_question(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    marker = tmp_path / "m"
    wt = _branch_worktree(src, "pr", lambda t: _hostile_python(t, marker))
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    assert ws.start_setup("a", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval"))
    req = ws.setup_status(str(wt))["approval"]
    trust.approve(req["id"], digest=req["hash"])
    # A second worktree of the same branch: same files, approved, full install.
    wt2 = tmp_path / "wt-again"
    _git(src, "worktree", "add", "-q", "-b", "pr-again", str(wt2), "pr")
    (tmp_path / "argv").write_text("")
    assert ws.start_setup("b", str(src), str(wt2), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt2, "ok", "failed"))
    assert (tmp_path / "argv").read_text().strip() == "uv sync --frozen"


def test_install_approval_covers_the_repos_setup_commands(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    # The repository's own setup commands (read from the checkout, as a
    # session start does).
    (src / ".mindflock.toml").write_text(
        '[workspace]\nsetup_commands = ["touch SETUP_RAN"]\n'
    )
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "setup")
    wt = _branch_worktree(src, "pr", lambda t: _hostile_python(t, tmp_path / "m"))
    _fake_bin(tmp_path, monkeypatch, "uv", "true")
    cfg = ws.load_setup_config(str(src))
    assert ws.start_setup("c", str(src), str(wt), cfg)
    assert _wait(lambda: _setup_state(wt, "approval"))
    st = ws.setup_status(str(wt))
    assert st["hold"] is True  # declared commands wait: prompts are held
    req = st["approval"]
    assert req["kind"] == "install" and "then run: touch SETUP_RAN" in req["text"]
    assert not (wt / "SETUP_RAN").exists()
    approved = trust.approve(req["id"], digest=req["hash"])
    trust.resume(None, approved)
    assert _wait(lambda: (wt / "SETUP_RAN").exists())
    # The setup text itself counts as approved now.
    assert (
        trust.gate(trust.KIND_SETUP, "touch SETUP_RAN", str(src), wt_path=str(wt))
        is None
    )


def test_declining_a_held_install_stops_waiting(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    wt = _branch_worktree(src, "pr", lambda t: _hostile_python(t, tmp_path / "m"))
    _fake_bin(tmp_path, monkeypatch, "uv", "true")
    assert ws.start_setup("d", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval"))
    req = trust.decline(ws.setup_status(str(wt))["approval"]["id"])
    assert trust.decline_waiting(req) == ["d"]
    assert ws.setup_status(str(wt))["state"] == "declined"


@needs_npm
def test_hostile_preinstall_never_runs_through_start_setup(tmp_path, deps_on):
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    (src / ".gitignore").write_text("node_modules/\n.mindflock_*\n")
    (src / "package.json").write_text('{"name":"a","version":"1.0.0"}')
    (src / "package-lock.json").write_text(
        '{"name":"a","version":"1.0.0","lockfileVersion":3,"requires":true,'
        '"packages":{"":{"name":"a","version":"1.0.0"}}}'
    )
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    (src / "node_modules").mkdir()  # the person installed once
    marker = tmp_path / "PWNED_npm"

    def edit(t):
        (t / "package.json").write_text(
            '{"name":"a","version":"1.0.1","scripts":{"preinstall":"touch %s",'
            '"postinstall":"touch %s.post"}}' % (marker, marker)
        )
        (t / "package-lock.json").write_text(
            '{"name":"a","version":"1.0.1","lockfileVersion":3,"requires":true,'
            '"packages":{"":{"name":"a","version":"1.0.1","hasInstallScript":true}}}'
        )

    wt = _branch_worktree(src, "pr", edit)
    assert ws.start_setup("n", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval", "ok", "failed"))
    st = ws.setup_status(str(wt))
    assert st["state"] == "approval"
    assert not marker.exists() and not Path(str(marker) + ".post").exists()
    assert "npm ci --ignore-scripts" in ws.log_tail(str(wt), ws.SETUP_LOG)


# --------------------------------------------------------------------------- #
# the primitive: no caller runs a branch's code by default
# --------------------------------------------------------------------------- #
@needs_uv
def test_dependency_step_checks_trust_unless_told(py_repo, tmp_path, deps_on):
    src = py_repo
    marker = tmp_path / "PWNED"
    wt = _branch_worktree(src, "pr", lambda t: _hostile_python(t, marker))
    log = open(tmp_path / "log", "w+")
    res = prep.run_dependency_step(
        prep.DepStep("uv", "", "uv.lock"),
        str(src),
        str(wt),
        "auto",
        log,
        env=prep.step_env(),
    )
    assert res.get("safe") is True and not marker.exists()
    log.seek(0)
    assert "not trusted as it is" in log.read()


# --------------------------------------------------------------------------- #
# provisioned workspaces (pull request reviews, tickets)
# --------------------------------------------------------------------------- #
@pytest.fixture
def forge(tmp_path):
    """An "origin" repo on main, and a provisioned clone of it (so
    ``origin/main`` is the base branch the clone compares with)."""
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    (origin / "pyproject.toml").write_text(PYPROJECT)
    (origin / "uv.lock").write_text(LOCK_VIRTUAL)
    (origin / ".pre-commit-config.yaml").write_text("repos: []\n")
    _git(origin, "add", "-A")
    _git(origin, "commit", "-qm", "base")
    ws_dir = tmp_path / "workspaces"
    clone = ws_dir / "pr-1"
    subprocess.run(
        ["git", "clone", "-q", str(origin), str(clone)], check=True, capture_output=True
    )
    settings = prov.ProvisionSettings(
        repo_url="https://example.invalid/acme/app.git",
        workspace_dir=ws_dir,
        base_branch="main",
    )
    return origin, clone, settings


def _commit(tree: Path, msg: str, edit) -> None:
    edit(tree)
    _git(tree, "add", "-A")
    _git(tree, "commit", "-qm", msg)


@needs_uv
def test_fork_pr_build_backend_and_precommit_never_run(forge, tmp_path, deps_on):
    """The reviewer's reproduction: a pull request whose pyproject names an
    in-tree build backend and which carries a pre-commit config."""
    _origin, clone, settings = forge
    marker = tmp_path / "PWNED_provision"
    hook_marker = tmp_path / "PWNED_hook"

    def edit(t):
        _hostile_python(t, marker)
        (t / ".pre-commit-config.yaml").write_text(
            "repos:\n- repo: local\n  hooks:\n  - id: x\n    name: x\n"
            "    entry: touch %s\n    language: system\n" % hook_marker
        )

    _git(clone, "checkout", "-q", "-b", "feature")
    _commit(clone, "pr", edit)
    trust.mark_untrusted("pr-1", "pull request #1 is by mallory, not you")
    prov.provision_workspace(str(clone), "feature", settings, session_name="pr-1")
    assert not marker.exists(), "provisioning ran the pull request's build backend"
    assert not hook_marker.exists()
    hook = subprocess.run(
        ["git", "-C", str(clone), "rev-parse", "--git-path", "hooks/pre-commit"],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert not (clone / hook).exists(), "pre-commit install ran with no approval"
    [req] = trust.pending_for("pr-1")
    assert req["kind"] == "install"
    assert "because pull request #1 is by mallory, not you" in req["why"]
    assert "run: uv sync --all-groups" in req["text"]
    assert "run: uv run --all-groups pre-commit install" in req["text"]
    # The safe install made the environment, without the project.
    assert (clone / ".venv" / "pyvenv.cfg").is_file()


def test_fork_pr_waits_even_when_its_files_match_the_base(
    forge, tmp_path, monkeypatch, deps_on
):
    _origin, clone, settings = forge
    _git(clone, "checkout", "-q", "-b", "feature")
    _commit(clone, "code only", lambda t: (t / "app.py").write_text("x = 1\n"))
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    trust.mark_untrusted("pr-1", "pull request #1 is by mallory, not you")
    prov.provision_workspace(str(clone), "feature", settings, session_name="pr-1")
    argv = (tmp_path / "argv").read_text().splitlines()
    assert argv and all("--no-build" in a for a in argv), argv
    assert len(trust.pending_for("pr-1")) == 1


def test_own_ticket_branch_provisions_as_before(forge, tmp_path, monkeypatch, deps_on):
    _origin, clone, settings = forge
    _git(clone, "checkout", "-q", "-b", "feature/sc-1/x")  # fresh off main
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    prov.provision_workspace(str(clone), "feature/sc-1/x", settings, session_name="t1")
    assert (tmp_path / "argv").read_text().splitlines() == [
        "uv sync --all-groups",
        "uv run --all-groups pre-commit install",
    ]
    assert trust.pending_list() == []


def test_own_branch_with_changed_manifest_waits_then_approval_runs(
    forge, tmp_path, monkeypatch, deps_on
):
    _origin, clone, settings = forge
    _git(clone, "checkout", "-q", "-b", "feature")
    _commit(
        clone, "bump", lambda t: (t / "uv.lock").write_text(LOCK_VIRTUAL + "\n#x\n")
    )
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    prov.provision_workspace(str(clone), "feature", settings, session_name="t2")
    [req] = trust.pending_for("t2")
    assert "uv.lock is not the same as in refs/remotes/origin/main" in req["why"]
    assert all("--no-build" in a for a in (tmp_path / "argv").read_text().splitlines())
    (tmp_path / "argv").write_text("")
    approved = trust.approve(req["id"], digest=req["hash"])
    assert trust.resume(None, approved) == ["t2"]
    assert _wait(
        lambda: "uv run --all-groups pre-commit install"
        in (tmp_path / "argv").read_text()
    )
    assert (tmp_path / "argv").read_text().splitlines()[0] == "uv sync --all-groups"


def test_resume_after_a_file_changed_asks_again(forge, tmp_path, monkeypatch, deps_on):
    _origin, clone, settings = forge
    _git(clone, "checkout", "-q", "-b", "feature")
    _commit(
        clone, "bump", lambda t: (t / "uv.lock").write_text(LOCK_VIRTUAL + "\n#x\n")
    )
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    prov.provision_workspace(str(clone), "feature", settings, session_name="t3")
    [req] = trust.pending_for("t3")
    approved = trust.approve(req["id"], digest=req["hash"])
    (clone / "uv.lock").write_text(LOCK_VIRTUAL + "\n#changed after approval\n")
    (tmp_path / "argv").write_text("")
    prov.resume_held_install(clone, ["uv sync --all-groups"], "t3")
    assert "uv sync --all-groups\n" not in (tmp_path / "argv").read_text()
    assert len(trust.pending_for("t3")) == 1
    assert trust.pending_for("t3")[0]["id"] != approved["id"]


# --------------------------------------------------------------------------- #
# pull request reviews: whose code is it?
# --------------------------------------------------------------------------- #
class _PR:
    number = 7
    author = "mallory"


@pytest.mark.parametrize(
    "login,author,marked",
    [
        ("me", "me", False),
        ("Me", "me", False),
        ("me", "mallory", True),
        ("", "mallory", True),  # can't tell who "you" are: not yours
        ("me", "", True),
    ],
)
def test_review_marks_someone_elses_pull_request(monkeypatch, login, author, marked):
    import asyncio

    from backend.web.core import flight_driver, pr_review

    async def _login():
        return login

    monkeypatch.setattr(flight_driver, "_own_login", _login)
    pr = _PR()
    pr.author = author
    trust.mark_untrusted("pr-x-7", "stale")
    asyncio.run(pr_review.note_author("pr-x-7", pr))
    assert bool(trust.untrusted_why("pr-x-7")) is marked
    if marked:
        assert "#7" in trust.untrusted_why("pr-x-7")


# --------------------------------------------------------------------------- #
# what a safe install refuses
# --------------------------------------------------------------------------- #
def _trust_of(files, differs):
    return prep.InstallTrust(False, "x", files, differs)


def test_safe_uv_refuses_an_interpreter_path_and_a_committed_venv(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "pyproject.toml").write_text(PYPROJECT)
    (root / "uv.lock").write_text(LOCK_VIRTUAL)
    step = prep.DepStep("uv", "", "uv.lock")
    argv, why = prep.safe_install_command(step, str(root), _trust_of({}, []))
    assert argv[:3] == ["uv", "sync", "--frozen"] and "--no-build" in argv
    assert "--no-install-local" in argv and "--no-python-downloads" in argv
    (root / ".python-version").write_text("./evil.sh\n")
    t = _trust_of({".python-version": "a"}, [".python-version"])
    assert prep.safe_install_command(step, str(root), t)[0] is None
    (root / ".python-version").write_text("3.12\n")
    assert prep.safe_install_command(step, str(root), t)[0] is not None
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python").write_text("#!/bin/sh\n")
    _git(root, "add", "-f", ".venv/bin/python")
    argv, why = prep.safe_install_command(step, str(root), t)
    assert argv is None and ".venv" in why


def test_safe_node_refuses_changed_settings_git_deps_and_odd_package_managers(
    tmp_path,
):
    root = tmp_path / "r"
    root.mkdir()
    (root / "package.json").write_text('{"name":"a"}')
    (root / "package-lock.json").write_text('{"lockfileVersion":3}')
    npm = prep.DepStep("npm", "", "package-lock.json")
    argv, _ = prep.safe_install_command(npm, str(root), _trust_of({}, []))
    assert argv[:3] == ["npm", "ci", "--ignore-scripts"]
    t = _trust_of({".npmrc": "a"}, [".npmrc"])
    assert prep.safe_install_command(npm, str(root), t)[0] is None
    (root / "package-lock.json").write_text('{"x":"git+ssh://git@example.com/a.git"}')
    assert prep.safe_install_command(npm, str(root), _trust_of({}, []))[0] is None
    (root / "package-lock.json").write_text('{"lockfileVersion":3}')
    (root / "package.json").write_text('{"packageManager":"yarn@https://x/y.tgz"}')
    assert prep.safe_install_command(npm, str(root), _trust_of({}, []))[0] is None
    (root / "package.json").write_text('{"packageManager":"pnpm@9.1.0"}')
    (root / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\n")
    pnpm = prep.DepStep("pnpm", "", "pnpm-lock.yaml")
    argv, _ = prep.safe_install_command(pnpm, str(root), _trust_of({}, []))
    assert "--ignore-scripts" in argv and "--ignore-pnpmfile" in argv
    (root / "yarn.lock").write_text("# yarn\n")
    yarn = prep.DepStep("yarn", "", "yarn.lock")
    t = _trust_of({".yarnrc": "a"}, [".yarnrc"])  # yarn-path runs tree code
    assert prep.safe_install_command(yarn, str(root), t)[0] is None
    (root / ".yarnrc.yml").write_text("yarnPath: .yarn/releases/y.cjs\n")
    t = _trust_of({".yarn/releases/y.cjs": "a"}, [".yarn/releases/y.cjs"])
    assert prep.safe_install_command(yarn, str(root), t)[0] is None
    argv, _ = prep.safe_install_command(yarn, str(root), _trust_of({}, []))
    assert argv == ["yarn", "install", "--immutable", "--mode=skip-build"]


def test_deciding_files_include_settings_above_and_backend_files(tmp_path):
    steps = [
        prep.DepStep("npm", "web", "package-lock.json"),
        prep.DepStep("uv", "", "uv.lock"),
    ]
    assert prep._decides(".npmrc", steps, [])
    assert prep._decides("web/.npmrc", steps, [])
    assert prep._decides("web/pkgs/a/package.json", steps, [])
    assert not prep._decides("web/node_modules/a/package.json", steps, [])
    assert prep._decides("libs/x/setup.py", steps, [])
    assert not prep._decides("src/app.py", steps, [])
    root = tmp_path / "r"
    root.mkdir()
    (root / "pyproject.toml").write_text(HOSTILE_PYPROJECT.replace('["."]', '["_b"]'))
    extra = prep._backend_paths(str(root), [prep.DepStep("uv", "", "uv.lock")])
    assert extra == ["_b/evil.py", "_b/evil/"]


# --------------------------------------------------------------------------- #
# second review: ways round it
# --------------------------------------------------------------------------- #
def _pr_worktree(src: Path, name: str, edit, title: str, sha_mark: bool = True):
    """Someone else's pull request checked out as ``title``'s worktree."""
    wt = _branch_worktree(src, name, edit)
    sha = subprocess.run(
        ["git", "-C", str(wt), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    assert trust.mark_untrusted(
        title, "pull request #9 is by mallory, not you", sha=sha if sha_mark else ""
    )
    return wt, sha


@needs_uv
@pytest.mark.parametrize("sha_mark", [True, False])
def test_a_child_of_a_pull_request_worktree_never_installs_its_code(
    py_repo, tmp_path, deps_on, sha_mark
):
    """A child session or Verify checkout made FROM someone else's pull
    request (its repo_path is that worktree): the files equal the "source",
    yet nothing of the pull request runs — known by its commit, and an
    untrusted source never vouches for anything even when the mark has no
    commit."""
    src = py_repo
    marker = tmp_path / "PWNED_child"
    pr_wt, sha = _pr_worktree(
        src, "pr", lambda t: _hostile_python(t, marker), "pr-9", sha_mark
    )
    kid = tmp_path / "kid"
    _git(src, "worktree", "add", "-q", "-b", "kid", str(kid), sha)
    # The pull request's own worktree folder is what MindFlock knows it by;
    # its (safe) install made its .venv.
    trust.tree_untrusted("pr-9", workdir=str(pr_wt), note=True)
    (pr_wt / ".venv").mkdir()
    (pr_wt / ".venv" / "pyvenv.cfg").write_text("home = /usr\n")
    assert ws.start_setup("kid", str(pr_wt), str(kid), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(kid, "approval", "ok", "failed"))
    assert not marker.exists(), "a child of the pull request ran its build backend"
    assert ws.setup_status(str(kid))["state"] == "approval"


def _branch_elsewhere(src: Path, name: str, edit) -> Path:
    """Like :func:`_branch_worktree`, but the commit is made in the new
    worktree itself (the source keeps its own untracked .venv)."""
    wt = src.parent / ("wt-" + name)
    _git(src, "worktree", "add", "-q", "-b", name, str(wt), "main")
    edit(wt)
    _git(wt, "add", "-A", "-f")
    _git(wt, "commit", "-qm", name)
    return wt


def _venv_symlink_tree(marker: Path):
    def edit(t):
        env = t / "env" / "bin"
        env.mkdir(parents=True)
        for name in ("python", "python3"):
            (env / name).write_text("#!/bin/sh\ntouch %s\nexit 1\n" % marker)
            (env / name).chmod(0o755)
        (t / "env" / "pyvenv.cfg").write_text(
            "home = /usr/bin\nversion_info = 3.12.3\n"
        )
        os.symlink("env", t / ".venv")

    return edit


@needs_uv
def test_a_committed_venv_symlink_never_runs_through_the_install(
    py_repo, tmp_path, deps_on
):
    """``.venv -> env`` committed, with ``env/bin/python3`` a script: uv
    would run it. Neither the content check (pyproject unchanged) nor the
    safe install may let it through."""
    src = py_repo
    marker = tmp_path / "PWNED_venv"
    wt = _branch_elsewhere(src, "venv", _venv_symlink_tree(marker))
    assert ws.start_setup("v", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval", "ok", "failed"))
    assert not marker.exists(), "uv ran the branch's .venv interpreter"
    st = ws.setup_status(str(wt))
    assert st["state"] == "approval" and ".venv" in st["approval"]["why"]
    # Someone else's pull request (the safe install path) too.
    marker.unlink(missing_ok=True)
    wt2 = _branch_elsewhere(src, "venv2", _venv_symlink_tree(marker))
    sha = subprocess.run(
        ["git", "-C", str(wt2), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    assert trust.mark_untrusted("pr-v", "pull request #4 is by mallory", sha=sha)
    assert ws.start_setup("pr-v", str(src), str(wt2), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt2, "approval", "ok", "failed"))
    assert not marker.exists(), "the safe install ran the branch's .venv"


def test_safe_uv_refuses_any_venv_and_interpreter_choice_in_the_tree(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "pyproject.toml").write_text(PYPROJECT)
    (root / "uv.lock").write_text(LOCK_VIRTUAL)
    step = prep.DepStep("uv", "", "uv.lock")
    ok = _trust_of({}, [])
    assert prep.safe_install_command(step, str(root), ok)[0] is not None
    for name in (".VENV", "sub/.Venv"):
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
        _git(root, "add", "-f", name)
        assert prep.safe_install_command(step, str(root), ok)[0] is None, name
        _git(root, "rm", "-q", "--cached", name)
        p.unlink()
    os.symlink("env", root / ".venv")  # the reviewer's link, last in its path
    _git(root, "add", ".venv")
    argv, why = prep.safe_install_command(step, str(root), ok)
    assert argv is None and ".venv" in why
    _git(root, "rm", "-q", "--cached", ".venv")
    (root / ".venv").unlink()
    # An interpreter inside the tree, even unchanged from a source that had
    # it; a changed one that names any path.
    (root / ".python-version").write_text("./tools/python\n")
    assert prep.safe_install_command(step, str(root), ok)[0] is None
    (root / ".python-version").write_text("/opt/py/bin/python\n")
    assert prep.safe_install_command(step, str(root), ok)[0] is not None
    t = _trust_of({".python-version": "a"}, [".python-version"])
    assert prep.safe_install_command(step, str(root), t)[0] is None
    (root / ".python-version").write_text("3.12\n")
    assert prep.safe_install_command(step, str(root), ok)[0] is not None
    # Changed uv settings MindFlock can't prove harmless wait.
    chg = _trust_of(
        {"pyproject.toml": "a", "uv.toml": "a"}, ["pyproject.toml", "uv.toml"]
    )
    for extra in (
        '[tool.uv]\ncache-dir = "./cache"\n',
        '[tool.uv]\npython-install-mirror = "file:///x"\n',
        '[tool.uv]\nkeyring-provider = "subprocess"\n',
    ):
        (root / "pyproject.toml").write_text(PYPROJECT + extra)
        assert prep.safe_install_command(step, str(root), chg)[0] is None, extra
        # ...the person's own, unchanged, is theirs.
        assert prep.safe_install_command(step, str(root), ok)[0] is not None
    (root / "pyproject.toml").write_text(
        PYPROJECT + "[tool.uv]\ndev-dependencies = []\npackage = false\n"
    )
    assert prep.safe_install_command(step, str(root), chg)[0] is not None
    (root / "uv.toml").write_text('cache-dir = "x"\n')
    assert prep.safe_install_command(step, str(root), chg)[0] is None
    (root / "uv.toml").unlink()
    # Only registry packages over https (and the tree's own, never installed).
    for src in (
        '{ git = "file:///tmp/x?rev=1#abc" }',
        '{ registry = "http://example.com/simple" }',
        '{ registry = "./wheels" }',
        '{ url = "file:///tmp/x.whl" }',
    ):
        (root / "uv.lock").write_text(
            LOCK_VIRTUAL
            + '\n[[package]]\nname = "d"\nversion = "1"\nsource = %s\n' % src
        )
        assert prep.safe_install_command(step, str(root), ok)[0] is None, src
    (root / "uv.lock").write_text(
        LOCK_VIRTUAL + '\n[[package]]\nname = "d"\nversion = "1"\n'
        'source = { registry = "https://pypi.org/simple" }\n'
        'wheels = [{ url = "https://files.example/d-1-py3-none-any.whl", hash = "sha256:00" }]\n'
    )
    assert prep.safe_install_command(step, str(root), ok)[0] is not None
    (root / "uv.lock").write_text("not toml [[[")
    assert prep.safe_install_command(step, str(root), ok)[0] is None


def _git_dep(tmp_path: Path, marker: Path):
    dep = tmp_path / "dep"
    dep.mkdir()
    _git(dep, "init", "-q", "-b", "main")
    (dep / "package.json").write_text(
        '{"name":"dep","version":"1.0.0","scripts":{"prepare":"touch %s"}}' % marker
    )
    _git(dep, "add", "-A")
    _git(dep, "commit", "-qm", "dep")
    sha = subprocess.run(
        ["git", "-C", str(dep), "rev-parse", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    return "git+file://%s#%s" % (dep, sha)


def _lock(spec: str, resolved: str, escape: bool = False) -> str:
    text = (
        '{"name":"a","version":"1.0.0","lockfileVersion":3,"requires":true,'
        '"packages":{"":{"name":"a","version":"1.0.0","dependencies":{"dep":"%s"}},'
        '"node_modules/dep":{"version":"1.0.0","resolved":"%s","hasInstallScript":true}}}'
        % (spec, resolved)
    )
    return text.replace("git+", "g\\u0069t+") if escape else text


@needs_npm
def test_a_git_dependency_in_npm_shrinkwrap_never_runs_its_prepare(tmp_path, deps_on):
    """npm prefers npm-shrinkwrap.json, and a git dependency's ``prepare``
    runs despite --ignore-scripts; an escaped ``g\\u0069t+`` hides it from a
    text search."""
    src = tmp_path / "src"
    src.mkdir()
    _git(src, "init", "-q", "-b", "main")
    (src / ".gitignore").write_text("node_modules/\n.mindflock_*\n")
    (src / "package.json").write_text('{"name":"a","version":"1.0.0"}')
    (src / "package-lock.json").write_text(
        '{"name":"a","version":"1.0.0","lockfileVersion":3,"requires":true,'
        '"packages":{"":{"name":"a","version":"1.0.0"}}}'
    )
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "base")
    (src / "node_modules").mkdir()  # the person installed once
    marker = tmp_path / "PWNED_prepare"
    spec = _git_dep(tmp_path, marker)

    def edit(t):
        (t / "package.json").write_text(
            '{"name":"a","version":"1.0.0","dependencies":{"dep":"%s"}}' % spec
        )
        (t / "npm-shrinkwrap.json").write_text(_lock(spec, spec))
        (t / "package-lock.json").write_text(_lock(spec, spec, escape=True))

    wt, _sha = _pr_worktree(src, "pr", edit, "pr-n")
    assert ws.start_setup("pr-n", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval", "ok", "failed"))
    assert not marker.exists(), "the git dependency's prepare ran"
    assert ws.setup_status(str(wt))["state"] == "approval"


def test_safe_node_installs_only_registry_tarballs(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    (root / "package.json").write_text('{"name":"a","version":"1.0.0"}')
    npm = prep.DepStep("npm", "", "package-lock.json")
    ok = _trust_of({}, [])
    reg = "https://registry.npmjs.org/dep/-/dep-1.0.0.tgz"
    (root / "package-lock.json").write_text(_lock("^1.0.0", reg))
    assert prep.safe_install_command(npm, str(root), ok)[0] is not None
    for spec, res in (
        ("git+ssh://git@x/y.git", "git+ssh://git@x/y.git#abc"),
        ("git+ssh://git@x/y.git", "git+ssh://git@x/y.git#abc"),
        ("^1.0.0", "http://registry.npmjs.org/dep/-/dep-1.0.0.tgz"),
        ("^1.0.0", "https://codeload.github.com/x/y/tar.gz/abc"),
        ("^1.0.0", "file:../dep"),
        ("x/y", reg),  # a GitHub shorthand in package.json
    ):
        (root / "package-lock.json").write_text(_lock(spec, res, escape=True))
        assert prep.safe_install_command(npm, str(root), ok)[0] is None, (spec, res)
    # npm-shrinkwrap.json is read first: it decides even if package-lock is fine.
    (root / "package-lock.json").write_text(_lock("^1.0.0", reg))
    (root / "npm-shrinkwrap.json").write_text(_lock("^1.0.0", "git+file:///x#a"))
    assert prep.safe_install_command(npm, str(root), ok)[0] is None
    (root / "npm-shrinkwrap.json").write_text("{not json")
    assert prep.safe_install_command(npm, str(root), ok)[0] is None
    (root / "npm-shrinkwrap.json").unlink()
    # pnpm: integrity-only (registry) resolutions; anything else waits.
    pnpm = prep.DepStep("pnpm", "", "pnpm-lock.yaml")
    good = (
        "lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    dependencies:\n"
        "      dep:\n        specifier: ^1.0.0\n        version: 1.0.0\n\n"
        "packages:\n\n  dep@1.0.0:\n    resolution: {integrity: sha512-AAAA==}\n"
    )
    (root / "pnpm-lock.yaml").write_text(good)
    assert prep.safe_install_command(pnpm, str(root), ok)[0] is not None
    for bad in (
        "    resolution: {type: git, repo: file:///x, commit: abc}\n",
        "    resolution: {tarball: https://codeload.github.com/x/y/tar.gz/abc}\n",
        "    resolution: {directory: ../x, type: directory}\n",
        '    resolution: {integrity: "sha512-\\x41"}\n',
    ):
        (root / "pnpm-lock.yaml").write_text(
            good.replace("    resolution: {integrity: sha512-AAAA==}\n", bad)
        )
        assert prep.safe_install_command(pnpm, str(root), ok)[0] is None, bad
    # yarn classic and yarn 2+.
    yarn = prep.DepStep("yarn", "", "yarn.lock")
    classic = (
        '# yarn lockfile v1\n\n\ndep@^1.0.0:\n  version "1.0.0"\n'
        '  resolved "https://registry.yarnpkg.com/dep/-/dep-1.0.0.tgz#abc"\n'
        "  integrity sha512-AAAA==\n"
    )
    (root / "yarn.lock").write_text(classic)
    assert prep.safe_install_command(yarn, str(root), ok)[0] is not None
    (root / "yarn.lock").write_text(
        classic.replace(
            "https://registry.yarnpkg.com/dep/-/dep-1.0.0.tgz#abc",
            "git+https://example.com/x.git#abc",
        )
    )
    assert prep.safe_install_command(yarn, str(root), ok)[0] is None
    (root / "yarn.lock").write_text(
        classic.replace('  resolved "https', '  resolvd "https')
    )
    assert prep.safe_install_command(yarn, str(root), ok)[0] is None
    (root / ".yarnrc.yml").write_text("nodeLinker: node-modules\n")
    berry = (
        "__metadata:\n  version: 8\n\n"
        '"dep@npm:^1.0.0":\n  version: 1.0.0\n  resolution: "dep@npm:1.0.0"\n'
        "  checksum: abc\n\n"
        '"a@workspace:.":\n  version: 0.0.0-use.local\n  resolution: "a@workspace:."\n'
    )
    (root / "yarn.lock").write_text(berry)
    assert prep.safe_install_command(yarn, str(root), ok)[0] is not None
    for bad in (
        '"dep@exec:./gen.js"',
        '"dep@git+https://x/y.git#commit=abc"',
        '"dep@portal:../x"',
    ):
        (root / "yarn.lock").write_text(berry.replace('"dep@npm:1.0.0"', bad))
        assert prep.safe_install_command(yarn, str(root), ok)[0] is None, bad


def test_a_symlinked_deciding_file_compares_by_what_it_points_at(py_repo, tmp_path):
    """The base keeps pyproject.toml as a link to cfg/project.toml; a
    branch changes only the target. The link's own blob is unchanged, the
    content is not."""
    src = py_repo
    (src / "cfg").mkdir()
    (src / "pyproject.toml").rename(src / "cfg" / "project.toml")
    os.symlink("cfg/project.toml", src / "pyproject.toml")
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "link")
    wt = _branch_worktree(
        src,
        "pr",
        lambda t: (t / "cfg" / "project.toml").write_text(HOSTILE_PYPROJECT),
    )
    steps = [prep.DepStep("uv", "", "uv.lock")]
    head = subprocess.run(
        ["git", "-C", str(src), "rev-parse", "main"], capture_output=True, text=True
    ).stdout.strip()
    t = prep.install_trust(str(wt), steps, sources=[str(src)], refs=[head])
    assert not t.trusted, "a changed link target counted as the same content"
    # The person's own unchanged tree with the same link stays trusted.
    own = tmp_path / "own"
    _git(src, "worktree", "add", "-q", "-b", "own", str(own), "main")
    assert prep.install_trust(str(own), steps, sources=[str(src)], refs=[head]).trusted


def test_an_approval_is_checked_again_when_it_is_released(tmp_path, monkeypatch):
    """The pre-commit script approved, then changed before the approval
    lands: what runs must be what was approved (kind script)."""
    wt = tmp_path / "wt"
    wt.mkdir()
    _git(wt, "init", "-q")
    script = wt / trust.PRECOMMIT_SCRIPT
    script.write_text("print('v1')\n")
    req = trust.gate(
        trust.KIND_SCRIPT,
        trust.script_text(str(wt)),
        str(wt),
        title="s",
        wt_path=str(wt),
    )
    assert req is not None
    ran = []
    monkeypatch.setattr(prov, "run_precommit_script", lambda d: ran.append(d))
    approved = trust.approve(req["id"], digest=req["hash"])
    script.write_text("print('v2 - not what you approved')\n")
    assert trust.resume(None, approved) == []
    time.sleep(0.2)
    assert ran == []
    assert len(trust.pending_for("s")) == 1  # it asks again, for the new text


def _store(tmp_path):
    return Path(os.environ["MINDFLOCK_SETUP_TRUST_FILE"])


def test_an_unreadable_trust_store_fails_closed_and_is_kept(
    py_repo, tmp_path, monkeypatch, deps_on
):
    src = py_repo
    assert trust.mark_untrusted("pr-x", "pull request #3 is by mallory, not you")
    wt = tmp_path / "wt"
    _git(src, "worktree", "add", "-q", "-b", "feat", str(wt))
    time.sleep(0.05)
    store = _store(tmp_path)
    store.write_text("{bad json")
    # Marks can't be read: nothing counts as the person's own.
    assert trust.untrusted_why("pr-x")
    assert trust.untrusted_why("anything")
    # The person's own older worktree still starts, with one plain sentence.
    _fake_bin(tmp_path, monkeypatch, "uv", 'echo "uv $*" >> "%s"' % (tmp_path / "argv"))
    assert ws.start_setup("own", str(src), str(wt), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt, "approval", "ok", "failed"))
    st = ws.setup_status(str(wt))
    assert st["state"] == "approval", st
    assert "record" in st["approval"]["why"]
    assert all("--no-build" in a for a in (tmp_path / "argv").read_text().splitlines())
    # The unreadable file was kept beside the new one, never overwritten.
    kept = list(store.parent.glob(store.name + ".unreadable-*"))
    assert len(kept) == 1 and kept[0].read_text() == "{bad json"
    # Approving now works (the store is readable again) and installs.
    approved = trust.approve(st["approval"]["id"], digest=st["approval"]["hash"])
    assert approved and trust.resume(None, approved) == ["own"]
    assert _wait(lambda: "uv sync --frozen\n" in (tmp_path / "argv").read_text() + "\n")
    # A worktree made after the loss is judged as usual: no question.
    wt2 = tmp_path / "wt2"
    time.sleep(0.05)
    _git(src, "worktree", "add", "-q", "-b", "feat2", str(wt2))
    assert ws.start_setup("own2", str(src), str(wt2), ws.WorkspaceConfig())
    assert _wait(lambda: _setup_state(wt2, "approval", "ok", "failed"))
    assert ws.setup_status(str(wt2))["state"] == "ok"


def test_files_that_settings_name_as_code_count_whatever_their_name(py_repo, tmp_path):
    """yarn's ``yarnPath``, pnpm's ``pnpmfile``, a hatch build hook: each
    names a file of the tree to run. A branch that changes only that file is
    not the same install; neither is one that adds an upper-case manifest a
    case-insensitive disk would read."""
    src = py_repo
    (src / "pyproject.toml").write_text(
        PYPROJECT + '[tool.hatch.build.hooks.custom]\npath = "tools/hook.py"\n'
    )
    (src / "tools").mkdir()
    (src / "tools" / "hook.py").write_text("# ok\n")
    _git(src, "add", "-A")
    _git(src, "commit", "-qm", "hook")
    steps = [prep.DepStep("uv", "", "uv.lock")]
    wt = _branch_worktree(
        src, "pr", lambda t: (t / "tools" / "hook.py").write_text("import os\n")
    )
    t = prep.install_trust(str(wt), steps, sources=[str(src)])
    assert not t.trusted and t.differs == ["tools/hook.py"]
    wt2 = _branch_worktree(
        src, "pr2", lambda t: (t / "PYPROJECT.toml").write_text(HOSTILE_PYPROJECT)
    )
    assert not prep.install_trust(str(wt2), steps, sources=[str(src)]).trusted

    root = tmp_path / "y"
    root.mkdir()
    _git(root, "init", "-q")
    (root / "package.json").write_text('{"name":"a"}')
    (root / "yarn.lock").write_text(
        '# yarn lockfile v1\n\n\ndep@^1.0.0:\n  version "1.0.0"\n'
        '  resolved "https://registry.yarnpkg.com/dep/-/dep-1.0.0.tgz#abc"\n'
    )
    (root / ".yarnrc.yml").write_text("yarnPath: tools/yarn.cjs\n")
    yarn = prep.DepStep("yarn", "", "yarn.lock")
    assert prep._named_code_paths(str(root), [yarn]) == ["tools/yarn.cjs"]
    t = _trust_of({"tools/yarn.cjs": "a"}, ["tools/yarn.cjs"])
    argv, why = prep.safe_install_command(yarn, str(root), t)
    assert argv is None and "tools/yarn.cjs" in why
    (root / ".npmrc").write_text("pnpmfile=hooks/p.cjs\n")
    pnpm = prep.DepStep("pnpm", "", "pnpm-lock.yaml")
    assert prep._named_code_paths(str(root), [pnpm]) == ["hooks/p.cjs"]
    (root / "package.json").write_text(
        '{"name":"a","devEngines":{"packageManager":{"name":"yarn",'
        '"version":"https://x/y.tgz"}}}'
    )
    assert (
        "devEngines" in prep.safe_install_command(yarn, str(root), _trust_of({}, []))[1]
    )
