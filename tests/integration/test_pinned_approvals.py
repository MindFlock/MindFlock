"""In someone else's folder an approval covers exactly that folder's content.

``npm test`` stays the same text when a pull request changes what it runs, so
an approval given for the repository (or for another pull request) must not
start it there."""

import os
import subprocess
import time

import pytest

from backend import providers, worktree_prepare
from backend.providers import tree_guard
from backend.web.core import setup_trust, worktree_setup
from tests.integration.test_agent_tree_trust import (  # noqa: F401 — fixture
    _add_worktree,
    _branch,
    _git,
    _w,
    repo,
)

CHECK = '[workspace]\ncheck_command = "sh check.sh"\n'
SETUP = '[workspace]\nsetup_commands = ["sh setup.sh"]\n'


def _settle(wt, status):
    for _ in range(100):
        st = status(str(wt)) or {}
        if st.get("state") not in (None, "running"):
            return st["state"]
        time.sleep(0.05)
    raise AssertionError("never settled: %s" % st)


def _pr(repo, name, files):
    sha = _branch(repo, name, lambda w: [_w(w, p, t) for p, t in files.items()])
    wt = _add_worktree(repo, name, name, sha)
    setup_trust.mark_untrusted(name, "by mallory", sha=sha)
    tree_guard._CACHE.clear()
    return wt


def _own(repo, files):
    sha = _branch(repo, "mine", lambda w: [_w(w, p, t) for p, t in files.items()])
    return _add_worktree(repo, "mine", "mine", sha)


def _approve_all():
    for q in setup_trust.pending_list():
        setup_trust.approve(q["id"], digest=q["hash"])


def _check(title, wt):
    worktree_setup.start_check(title, str(wt), "sh check.sh")
    return _settle(wt, worktree_setup.check_status)


def test_an_approved_check_does_not_run_what_a_pull_request_put_behind_it(repo):
    own = _own(repo, {"check.sh": "true\n", ".mindflock.toml": CHECK})
    assert _check("mine", own) == "approval"
    _approve_all()
    assert _check("mine", own) == "ok"
    _w(own, "more.txt", "the person's own edits never ask again")
    assert _check("mine", own) == "ok"

    pr = _pr(repo, "pr-1", {"check.sh": "touch RAN\n", ".mindflock.toml": CHECK})
    assert _check("pr-1", pr) == "approval"
    assert not (pr / "RAN").exists()
    _approve_all()
    assert _check("pr-1", pr) == "ok"  # exactly what was approved
    assert (pr / "RAN").exists()

    _w(pr, "check.sh", "touch RAN2\n")  # a later push, or an edit
    assert _check("pr-1", pr) == "approval"
    assert not (pr / "RAN2").exists()


def test_an_approved_setup_covers_one_pull_request_only(repo):
    def setup(name):
        wt = _pr(
            repo, name, {"setup.sh": "touch RAN-%s\n" % name, ".mindflock.toml": SETUP}
        )
        cfg = worktree_setup.load_setup_config(str(wt), str(wt))
        worktree_setup.start_setup(name, str(repo["work"]), str(wt), cfg)
        return wt, cfg, _settle(wt, worktree_setup.setup_status)

    one, cfg, state = setup("pr-1")
    assert state == "approval"
    _approve_all()
    worktree_setup.start_setup("pr-1", str(repo["work"]), str(one), cfg, resume=True)
    assert _settle(one, worktree_setup.setup_status) == "ok"
    assert (one / "RAN-pr-1").exists()
    two, _cfg, state = setup("pr-2")
    assert state == "approval" and not (two / "RAN-pr-2").exists()


def test_unchanged_cli_configuration_still_asks_when_it_may_start_changed_code(repo):
    """``.codex/config.toml`` is the base branch's; the script it starts isn't."""
    work = repo["work"]
    _w(work, ".codex/config.toml", '[mcp_servers.x]\ncommand = "sh"\nargs = ["x.sh"]\n')
    _w(work, "x.sh", "true\n")
    _git(work, "add", "-A")
    _git(work, "-c", "core.hooksPath=/dev/null", "commit", "-qm", "codex config")
    _git(work, "push", "-q", "--no-verify", "origin", "main")
    _git(work, "fetch", "-q")
    pr = _pr(repo, "pr-3", {"x.sh": "touch RAN\n"})
    codex = providers.resolve("codex")

    def launch():
        tree_guard.guard_args(
            codex, title="pr-3", tmux_name="mindflock_pr-3", workdir=str(pr)
        )
        return tree_guard.read_state("mindflock_pr-3")[0]

    assert launch() == tree_guard.HOLD
    _approve_all()
    assert launch() == tree_guard.APPROVED
    codex.install_activity_hooks(str(pr), "mindflock_pr-3")
    assert launch() == tree_guard.APPROVED  # MindFlock's own hooks aren't a change
    _w(pr, "x.sh", "touch RAN2\n")
    assert launch() == tree_guard.HOLD


def test_tree_id_sees_every_change_and_leaves_the_repository_alone(repo):
    wt = _own(repo, {"a.txt": "1", "sub/b.txt": "2", ".gitignore": "ignored\n"})
    first = worktree_prepare.tree_id(str(wt))
    assert _git(wt, "rev-parse", "HEAD^{tree}").stdout.strip() in first
    seen = {first}
    for path, text in (("a.txt", "x"), ("a.txt", "y"), ("new.txt", "n")):
        _w(wt, path, text)
        seen.add(worktree_prepare.tree_id(str(wt)))
    assert len(seen) == 4
    now = worktree_prepare.tree_id(str(wt))
    _w(wt, "ignored", "x")
    _w(wt, ".mindflock_check.json", "{}")
    assert worktree_prepare.tree_id(str(wt)) == now
    assert worktree_prepare.tree_id(str(wt / "sub")) == now
    assert _git(wt, "diff", "--cached", "--name-only").stdout == ""
    assert worktree_prepare.tree_id(str(repo["tmp"] / "nowhere")) == ""


def test_work_on_the_configured_base_is_the_persons(repo, monkeypatch):
    """A colleague's pull request merged into ``staging``: a branch made from
    staging is the person's own work for every asker, not only the launch."""
    from backend import repo_base

    work, nohooks = repo["work"], ("-c", "core.hooksPath=/dev/null")
    sha = _branch(repo, "feat", lambda w: _w(w, "f.py", "1"))
    setup_trust.mark_untrusted("pr-8", "by bob", sha=sha)
    subprocess.run(["git", "-C", str(work), "branch", "staging", sha], check=True)
    _git(work, *nohooks, "push", "-q", "--no-verify", "origin", "staging")
    _git(work, "fetch", "-q")
    own = _add_worktree(repo, "mine", "mine", "origin/staging")
    assert setup_trust.tree_untrusted("mine", workdir=str(own))
    monkeypatch.setattr(repo_base, "configured", lambda *_a: ["staging"])
    new = _add_worktree(repo, "mine2", "mine2", "origin/staging")
    assert setup_trust.tree_untrusted("mine2", workdir=str(new)) == ""
    # The folder found to be someone else's before asks its person once.
    assert setup_trust.tree_untrusted("mine", workdir=str(own))
    assert setup_trust.folder_request(str(own))


@pytest.mark.parametrize("committed", [False, True])
def test_the_first_launch_marker_follows_the_launcher(repo, committed):
    """A review from before marks were kept resumes its conversation; a marker
    the pull request itself commits says nothing."""
    from backend.session import provisioned

    files = {"x": "1"}
    if committed:
        files[provisioned.STARTED_MARKER] = ""
    wt = _pr(repo, "pr-9", files)
    if not committed:
        _w(wt, provisioned.STARTED_MARKER, "")
    provisioned.write_launcher(str(wt), "ticket", program="claude")
    marker = provisioned.started_path(str(wt))
    assert not marker.startswith(str(wt) + os.sep)
    assert os.path.exists(marker) is (not committed)
    if not committed:
        setup_trust.clear_untrusted("pr-9")
        tree_guard._CACHE.clear()
        provisioned.write_launcher(str(wt), "ticket", program="claude")
        assert provisioned.started_path(str(wt)) == str(wt / provisioned.STARTED_MARKER)
        assert (wt / provisioned.STARTED_MARKER).exists()


def test_tree_id_reads_the_files_not_what_git_makes_of_them(repo):
    """``ident`` hides what is between ``$Id:`` and ``$`` from git, an index
    can say "assume unchanged", and a nested repository is one name to git."""
    wt = _own(
        repo,
        {
            "r.sh": "echo $Id$\n",
            "b.sh": "true\n",
            "c.sh": "true\n",
            ".gitattributes": "r.sh ident\n*.sh text\n",
        },
    )
    (wt / "nested").mkdir()
    _git(wt / "nested", "init", "-q")
    _git(wt, "update-index", "--assume-unchanged", "b.sh")
    _git(wt, "update-index", "--skip-worktree", "c.sh")
    seen = {worktree_prepare.tree_id(str(wt))}
    for path, text in (
        ("r.sh", "echo $Id: x; touch PWN; : $\n"),
        ("b.sh", "evil\n"),
        ("c.sh", "evil\n"),
        ("nested/a", "1"),
        ("nested/a", "2"),
    ):
        _w(wt, path, text)
        seen.add(worktree_prepare.tree_id(str(wt)))
    os.chmod(wt / "r.sh", 0o755)
    seen.add(worktree_prepare.tree_id(str(wt)))
    assert len(seen) == 7 and "" not in seen


def _hooked(repo, monkeypatch, name):
    """A pull request that adds a ``post-index-change`` hook to the tracked
    hooks folder the repository uses."""
    hook = ".githooks/post-index-change"
    out = repo["tmp"] / "hook-ran"
    monkeypatch.setenv("HOOK_OUT", str(out))

    def tree(w):
        _w(w, hook, '#!/bin/sh\necho ran >> "$HOOK_OUT"\n')
        os.chmod(w / hook, 0o755)
        _w(w, "a.txt", "1")

    sha = _branch(repo, name, tree)
    wt = _add_worktree(repo, name, name, sha)
    setup_trust.mark_untrusted(name, "by mallory", sha=sha)
    tree_guard._CACHE.clear()
    _git(repo["work"], "config", "core.hooksPath", ".githooks")
    out.unlink(missing_ok=True)
    return wt, out


def _stale(wt):
    """Make git want to write the index again."""
    later = time.time() + 5
    os.utime(wt / "a.txt", (later, later))


def test_background_git_runs_no_hook_of_the_tree(repo, monkeypatch):
    import asyncio

    from backend.web import server

    wt, out = _hooked(repo, monkeypatch, "pr-h")
    _stale(wt)
    server._is_dirty(str(wt))
    worktree_prepare.tree_id(str(wt))
    worktree_setup.start_check("pr-h", str(wt), "sh check.sh")

    async def status():
        p = await asyncio.create_subprocess_exec("git", "-C", str(wt), "status")
        await p.wait()

    _stale(wt)
    asyncio.run(status())
    _w(wt, "new.txt", "x")
    subprocess.run(["git", "add", "-A"], cwd=wt, check=True)
    subprocess.run(["git", "reset", "-q"], cwd=wt, check=True, env=dict(os.environ))
    assert not out.exists()
    # The real setting is still what MindFlock reads.
    cp = subprocess.run(
        ["git", "config", "core.hooksPath"], cwd=wt, capture_output=True, text=True
    )
    assert cp.stdout.strip() == ".githooks"


def test_git_in_such_a_sessions_terminal_runs_no_hook(repo, monkeypatch):
    from backend.providers import agent_limits

    wt, out = _hooked(repo, monkeypatch, "pr-t")
    name = "mindflock_pr-t"
    tree_guard.guard_args(
        providers.resolve("claude"), title="pr-t", tmux_name=name, workdir=str(wt)
    )
    need = " ".join(tree_guard.read_meta(name)["need"])
    line = agent_limits.wrap_launch("claude %s" % need, name)
    prefix = tree_guard.git_prefix(title="pr-t", workdir=str(wt))
    assert prefix and prefix in line
    for before, ran in ((prefix, False), ("", True)):
        _stale(wt)
        _w(wt, "n%s" % ran, "x")
        subprocess.run(["sh", "-c", before + "git add -A"], cwd=wt, check=True)
        assert out.exists() is ran
    own = _add_worktree(repo, "own-t", "own-t", "main")
    assert tree_guard.git_prefix("mindflock_own-t", "own-t", str(own)) == ""


def test_the_persons_own_hooks_still_run():
    from backend import git_quiet

    for cmd in ("commit", "push", "checkout", "merge", "rebase", "config"):
        assert not git_quiet.quiet(["git", "-C", "/x", "-c", "a=b", cmd])
    for cmd in ("status", "diff", "add", "reset", "fetch", "branch", "update-ref"):
        assert git_quiet.quiet(["/usr/bin/git", "-C", "/x", "-c", "a=b", cmd])
    assert not git_quiet.quiet("git status") and not git_quiet.quiet(["ls"])
    env = git_quiet.no_hooks_env({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "a.b"})
    assert env["GIT_CONFIG_COUNT"] == "2" and env["GIT_CONFIG_KEY_0"] == "a.b"
    assert env["GIT_CONFIG_KEY_1"] == "core.hooksPath"
