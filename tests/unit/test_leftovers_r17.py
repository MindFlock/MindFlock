"""Judge 16's rulings Y1-Y3 and its note, by their premises.

Y1: before a Rewind, a PR refresh or a clone's resume overwrites a
checkout, a git clone nested in it that the reset would write a path in is
kept faithfully (its files as real blobs, never a gitlink) and named; when
that can't be made complete, nothing changes and the refusal names it.
Y2: Forget unlocks git's note only when every pin was made; a stopped
merge's index is kept too. Y3: the clone search skips nothing by name but
node_modules, has no depth stop, and says "May hold a whole clone" when it
didn't see everything. The note: a kept submodule repository stays
readable.

Each test has its own MindFlock home and Trash (``env``).
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401


def _rec(hid):
    return holding._read_file(os.path.join(holding.root(), hid, holding.RECORD))


def _worktree(env, name, branch=""):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch or "u/" + name, path)
    return path


def _lib(env, name="libsrc"):
    lib = os.path.join(str(env["tmp"]), name)
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "x.c", "orig\n")
    return lib


def _has(git_dir, obj):
    return (
        subprocess.run(
            ["git", "--git-dir", git_dir, "cat-file", "-e", obj], capture_output=True
        ).returncode
        == 0
    )


def _clone_snapshot(nested):
    """What the nested clone's own git holds: refs, HEAD, stash."""
    return (
        git(nested, "for-each-ref", "--format=%(refname) %(objectname)"),
        git(nested, "rev-parse", "HEAD"),
        git(nested, "stash", "list", "--format=%H %gs"),
    )


# --- Y1: a nested clone before an overwrite ------------------------------------


def _rewind_setup(env, monkeypatch, name="wr"):
    """A checkpoint taken while ``vendor/lib`` was vendored; then the copy is
    swapped for a clone of the library with an uncommitted fix, a branch of
    its own and a stash → (worktree, checkpoint sha, nested, flight, step)."""
    from backend.web.core import flight_driver, flights

    lib = _lib(env)
    w = _worktree(env, name)
    sha = commit(w, "vendor/lib/x.c", "orig\n")
    git(w, "rm", "-rq", "vendor")
    git(w, "commit", "-qm", "use a clone of the library")
    nested = os.path.join(w, "vendor", "lib")
    git(w, "clone", "-q", lib, nested)
    git(nested, "config", "user.email", "t@example.invalid")
    git(nested, "config", "user.name", "t")
    git(nested, "branch", "agent-side")
    write(os.path.join(nested, "x.c"), "stashed once\n")
    git(nested, "stash", "-q")
    write(os.path.join(nested, "x.c"), "the agent's fix, not committed yet\n")
    write(os.path.join(nested, "new.h"), "a header it added\n")
    monkeypatch.setattr(flights, "_airborne", lambda f: None)
    monkeypatch.setattr(flights, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(
        flight_driver,
        "_session_obs",
        lambda f, now, x: {"folder": w, "activity": "idle"},
    )
    step = {"id": "s1"}
    flight = {
        "id": "f1",
        "session": name,
        "steps": [step],
        "step_states": {"s1": {"detail": {"sha": sha, "repo": env["repo"]}}},
    }
    return w, sha, nested, flight, step


def test_y1_rewind_keeps_a_nested_clones_files_as_blobs_and_names_it(env, monkeypatch):
    from backend.web.core.flight_kinds import checkpoint

    w, sha, nested, flight, step = _rewind_setup(env, monkeypatch)
    before = _clone_snapshot(nested)
    fix = git(w, "hash-object", "vendor/lib/x.c")
    out = checkpoint.rewind(flight, step, {})
    assert out["clones"] == [
        "kept 2 files of vendor/lib, another git clone inside this folder"
    ]
    kept = out["kept"]
    tree = git(env["repo"], "ls-tree", "-r", kept, "vendor/lib")
    assert "160000" not in tree
    assert git(env["repo"], "rev-parse", kept + ":vendor/lib/x.c") == fix
    assert git(env["repo"], "show", kept + ":vendor/lib/new.h") == "a header it added"
    # The nested clone's own git is never touched: only its working files.
    assert _clone_snapshot(nested) == before
    assert git(w, "rev-parse", "HEAD") == sha
    row = next(p for p in holding.kept_pins(flat=True) if p["ref"] == kept)
    assert row["why"].endswith(
        "(kept 2 files of vendor/lib, another git clone inside this folder)"
    )


def test_y1_an_untracked_clone_the_reset_never_reaches_is_left_alone(env, monkeypatch):
    """reset --hard leaves an untracked folder alone: a clone at a path no
    target, HEAD or index names goes on, untouched and unnamed."""
    from backend.web.core.flight_kinds import checkpoint

    w, sha, nested, flight, step = _rewind_setup(env, monkeypatch)
    lib2 = _lib(env, "lib2")
    other = os.path.join(w, "tools", "gen")
    git(w, "clone", "-q", lib2, other)
    write(os.path.join(other, "x.c"), "its own uncommitted work\n")
    clones, bad, _p = holding._touched_clones(w, [sha])
    assert clones == ["vendor/lib"] and not bad
    out = checkpoint.rewind(flight, step, {})
    assert out["clones"] == [
        "kept 2 files of vendor/lib, another git clone inside this folder"
    ]
    assert open(os.path.join(other, "x.c")).read() == "its own uncommitted work\n"


def test_y1_nothing_touched_means_no_keep_of_the_clone(env, monkeypatch):
    from backend.web.core.flight_kinds import checkpoint
    from backend.web.core import flight_driver, flights

    lib = _lib(env)
    w = _worktree(env, "wq")
    sha = commit(w, "a.txt", "a\n")
    nested = os.path.join(w, "tools", "gen")
    git(w, "clone", "-q", lib, nested)
    write(os.path.join(nested, "x.c"), "uncommitted\n")
    monkeypatch.setattr(flights, "_airborne", lambda f: None)
    monkeypatch.setattr(flights, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(
        flight_driver,
        "_session_obs",
        lambda f, now, x: {"folder": w, "activity": "idle"},
    )
    step = {"id": "s1"}
    flight = {
        "id": "f1",
        "session": "wq",
        "steps": [step],
        "step_states": {"s1": {"detail": {"sha": sha, "repo": env["repo"]}}},
    }
    out = checkpoint.rewind(flight, step, {})
    assert "clones" not in out
    assert open(os.path.join(nested, "x.c")).read() == "uncommitted\n"


def _refusal(rel, verb):
    return holding.K_CLONE_REFUSE % (rel, verb)


def test_y1_an_unreadable_file_refuses_with_the_words_and_changes_nothing(
    env, monkeypatch
):
    from backend.web.core import flights
    from backend.web.core.flight_kinds import checkpoint

    w, sha, nested, flight, step = _rewind_setup(env, monkeypatch)
    secret = os.path.join(nested, "secret.key")
    write(secret, "unreadable\n")
    os.chmod(secret, 0)
    head = git(w, "rev-parse", "HEAD")
    try:
        with pytest.raises(flights.FlightError) as exc:
            checkpoint.rewind(flight, step, {})
    finally:
        os.chmod(secret, 0o600)
    assert _refusal("vendor/lib", "rewind") in str(exc.value)
    assert _refusal("vendor/lib", "rewind") == (
        "vendor/lib is another git clone inside this folder. MindFlock can't keep "
        "its uncommitted files, so it won't rewind over it. Commit or move it, "
        "then try again."
    )
    assert git(w, "rev-parse", "HEAD") == head
    assert open(os.path.join(nested, "x.c")).read() == (
        "the agent's fix, not committed yet\n"
    )
    assert not [p for p in holding.kept_pins(flat=True) if p["from"] == "rewind"]


def test_y1_over_the_cap_refuses(env, monkeypatch):
    from backend.web.core import flights
    from backend.web.core.flight_kinds import checkpoint

    w, sha, nested, flight, step = _rewind_setup(env, monkeypatch)
    monkeypatch.setattr(holding, "NESTED_KEEP_BYTES", 5)
    with pytest.raises(flights.FlightError) as exc:
        checkpoint.rewind(flight, step, {})
    assert _refusal("vendor/lib", "rewind") in str(exc.value)
    assert git(w, "rev-parse", "HEAD") != sha


def test_y1_a_file_where_the_clone_is_refuses(env, monkeypatch):
    """The checkpoint has a FILE at the path the clone's folder now takes:
    the reset would replace the folder, its .git with it."""
    from backend.web.core import flights
    from backend.web.core.flight_kinds import checkpoint
    from backend.web.core import flight_driver

    lib = _lib(env)
    w = _worktree(env, "wf")
    sha = commit(w, "vendor/lib", "a file once\n")
    git(w, "rm", "-q", "vendor/lib")
    git(w, "commit", "-qm", "gone")
    nested = os.path.join(w, "vendor", "lib")
    git(w, "clone", "-q", lib, nested)
    monkeypatch.setattr(flights, "_airborne", lambda f: None)
    monkeypatch.setattr(flights, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(
        flight_driver,
        "_session_obs",
        lambda f, now, x: {"folder": w, "activity": "idle"},
    )
    step = {"id": "s1"}
    flight = {
        "id": "f1",
        "session": "wf",
        "steps": [step],
        "step_states": {"s1": {"detail": {"sha": sha, "repo": env["repo"]}}},
    }
    assert holding._touched_clones(w, [sha])[1] == "vendor/lib"
    with pytest.raises(flights.FlightError) as exc:
        checkpoint.rewind(flight, step, {})
    assert _refusal("vendor/lib", "rewind") in str(exc.value)
    assert os.path.isdir(os.path.join(nested, ".git"))


def test_y1_a_clean_checkout_with_a_committed_gitlink_still_needs_a_keep(env):
    """No change git status can see, but the target writes files where a
    clone is tracked as a gitlink: needs_keep says yes."""
    lib = _lib(env)
    w = _worktree(env, "wg")
    sha = commit(w, "vendor/lib/x.c", "orig\n")
    git(w, "rm", "-rq", "vendor")
    nested = os.path.join(w, "vendor", "lib")
    git(w, "clone", "-q", lib, nested)
    subprocess.run(
        ["git", "-C", w, "add", "vendor/lib"], capture_output=True, check=True
    )
    git(w, "commit", "-qm", "the library as a gitlink")
    assert git(w, "status", "--porcelain") == ""
    assert holding.needs_keep(w, "", "", [sha])


def _pr(origin, head, number=9):
    from backend.ticket_ingestion.models import PullRequest

    return PullRequest(
        number=number,
        head_ref="feat",
        head_sha=head,
        base_ref="main",
        title="t",
        url="u",
        author="a",
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        repo="org/repo",
        clone_url=origin,
    )


def _pr_setup(env):
    """A PR whose head vendors ``vendor/lib``; the checkout from the last run
    has a clone of the library there with an uncommitted fix."""
    from backend.ticket_ingestion.config import PipelineConfig
    from backend.ticket_ingestion.pr_provisioner import PRProvisioner

    lib = _lib(env)
    head = commit(env["repo"], "vendor/lib/x.c", "orig\n")
    git(env["repo"], "rm", "-rq", "vendor")
    git(env["repo"], "commit", "-qm", "no vendor on main")
    origin = os.path.join(str(env["tmp"]), "origin.git")
    subprocess.run(["git", "clone", "-q", "--bare", env["repo"], origin], check=True)
    git(origin, "update-ref", "refs/pull/9/head", head)
    d = os.path.join(str(env["tmp"]), "pr-9")
    subprocess.run(["git", "clone", "-q", origin, d], check=True)
    git(d, "checkout", "-q", "-b", "feat")
    nested = os.path.join(d, "vendor", "lib")
    git(d, "clone", "-q", lib, nested)
    write(os.path.join(nested, "x.c"), "the agent's fix\n")
    prov = PRProvisioner(
        PipelineConfig(repo_url=origin, workspace_dir=Path(env["tmp"]))
    )
    return prov, _pr(origin, head), d, nested


def test_y1_a_pr_refresh_keeps_the_nested_clone_first(env):
    """Kept first; then git's own checkout refuses to write over the clone's
    untracked file (or writes it): either way the fix is kept."""
    from backend.ticket_ingestion.pr_provisioner import PRProvisioningError

    prov, pr, d, nested = _pr_setup(env)
    fix = git(d, "hash-object", "vendor/lib/x.c")
    before = _clone_snapshot(nested)
    try:
        asyncio.run(prov._checkout_pr_head(pr, Path(d)))
    except PRProvisioningError as exc:
        assert "would be overwritten" in str(exc)
        assert open(os.path.join(nested, "x.c")).read() == "the agent's fix\n"
    kept = [p for p in holding.kept_pins(flat=True) if p["from"] == "pr-refresh"]
    assert len(kept) == 1
    assert git(d, "rev-parse", kept[0]["sha"] + ":vendor/lib/x.c") == fix
    assert "kept 1 file of vendor/lib" in kept[0]["why"]
    assert _clone_snapshot(nested) == before


def test_y1_a_pr_refresh_refuses_what_it_cant_keep(env):
    from backend.ticket_ingestion.pr_provisioner import PRProvisioningError

    prov, pr, d, nested = _pr_setup(env)
    secret = os.path.join(nested, "secret.key")
    write(secret, "x\n")
    os.chmod(secret, 0)
    head = git(d, "rev-parse", "HEAD")
    try:
        with pytest.raises(PRProvisioningError) as exc:
            asyncio.run(prov._checkout_pr_head(pr, Path(d)))
    finally:
        os.chmod(secret, 0o600)
    assert _refusal("vendor/lib", "refresh the PR") in str(exc.value)
    assert git(d, "rev-parse", "HEAD") == head
    assert open(os.path.join(nested, "x.c")).read() == "the agent's fix\n"


def _resume_setup(env, monkeypatch):
    from backend.session import provisioned as pv

    lib = _lib(env)
    clone = os.path.join(str(env["tmp"]), "resume")
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    git(clone, "branch", "other")
    git(clone, "checkout", "-q", "-b", "u/s1")
    commit(clone, "vendor/lib/x.c", "orig\n")
    git(clone, "checkout", "-q", "other")
    nested = os.path.join(clone, "vendor", "lib")
    git(clone, "clone", "-q", lib, nested)
    write(os.path.join(nested, "x.c"), "the agent's fix\n")
    w = pv.ProvisionedCloneWorktree.__new__(pv.ProvisionedCloneWorktree)
    w.worktreePath, w.branchName, w.sessionName = clone, "u/s1", "s1"
    w._provision_settings = None
    w.baseCommitSHA = "x"
    monkeypatch.setattr(w, "_no_tree_hooks", lambda d: (), raising=False)
    return w, clone, nested


def test_y1_a_clone_resume_keeps_the_nested_clone_first(env, monkeypatch):
    w, clone, nested = _resume_setup(env, monkeypatch)
    fix = git(clone, "hash-object", "vendor/lib/x.c")
    before = _clone_snapshot(nested)
    try:
        w.Setup()
    except Exception:  # noqa: BLE001 — git may refuse the checkout itself
        pass
    kept = [p for p in holding.kept_pins(flat=True) if p["from"] == "resume"]
    assert len(kept) == 1
    assert git(clone, "rev-parse", kept[0]["sha"] + ":vendor/lib/x.c") == fix
    assert _clone_snapshot(nested) == before


def test_y1_a_clone_resume_refuses_what_it_cant_keep(env, monkeypatch):
    from backend.session.provisioned import ProvisionError

    w, clone, nested = _resume_setup(env, monkeypatch)
    secret = os.path.join(nested, "secret.key")
    write(secret, "x\n")
    os.chmod(secret, 0)
    try:
        with pytest.raises(ProvisionError) as exc:
            w.Setup()
    finally:
        os.chmod(secret, 0o600)
    assert _refusal("vendor/lib", "check out another branch") in str(exc.value)
    assert git(clone, "symbolic-ref", "HEAD") == "refs/heads/other"
    assert open(os.path.join(nested, "x.c")).read() == "the agent's fix\n"


# --- Y2: Forget unlocks only when every pin was made ---------------------------


def _to_lost(env, w):
    rec, err = holding.put(w, "t", repo=env["repo"])
    assert rec and not err, err
    assert holding.empty(rec["id"])[1] == ""
    shutil.rmtree(_rec(rec["id"])["trash_path"])
    return rec["id"], holding._name_of(_rec(rec["id"]))


def _admin(env, name):
    return os.path.join(env["repo"], ".git", "worktrees", name)


def _staged_kept(env, hid):
    return [
        p
        for p in holding.kept_pins(flat=True)
        if p["from"] == "staged" and hid in p["ref"]
    ]


def test_y2_a_stopped_merges_index_is_kept_with_each_staged_version(env):
    w = _worktree(env, "wm")
    base = commit(w, "a.txt", "base\n")
    commit(w, "b.txt", "base b\n")
    git(w, "checkout", "-q", "-b", "side", base)
    commit(w, "a.txt", "side\n")
    side = commit(w, "b.txt", "side b\n")
    git(w, "checkout", "-q", "u/wm")
    git(w, "branch", "-D", "side")
    commit(w, "a.txt", "mine\n")
    commit(w, "b.txt", "mine b\n")
    subprocess.run(["git", "-C", w, "merge", side], capture_output=True)
    write(os.path.join(w, "a.txt"), "resolved\n")
    git(w, "add", "a.txt")
    stages = {
        ln.split()[2]: ln.split()[1]
        for ln in git(w, "ls-files", "-s", "-u", "b.txt").splitlines()
    }
    hid, name = _to_lost(env, w)
    assert holding.forget(hid, name) == ""
    [pin] = _staged_kept(env, hid)
    tree = {
        ln.split("\t")[1]: ln.split()[2]
        for ln in git(env["repo"], "ls-tree", "-r", pin["sha"]).splitlines()
    }
    assert git(env["repo"], "show", pin["sha"] + ":a.txt") == "resolved"
    # b.txt was added on both sides: no common version (stage 1), so no .BASE.
    assert "1" not in stages and "b.txt.BASE" not in tree
    assert tree["b.txt.OURS"] == stages["2"]
    assert tree["b.txt.THEIRS"] == stages["3"]
    assert "b.txt" not in tree


def test_y2_intent_to_add_forgets_and_keeps_what_was_staged(env):
    w = _worktree(env, "wi")
    commit(w, "a.txt", "base\n")
    write(os.path.join(w, "a.txt"), "staged\n")
    git(w, "add", "a.txt")
    write(os.path.join(w, "later.txt"), "only intended\n")
    git(w, "add", "-N", "later.txt")
    staged = git(w, "rev-parse", ":a.txt")
    hid, name = _to_lost(env, w)
    assert holding.forget(hid, name) == ""
    [pin] = _staged_kept(env, hid)
    assert git(env["repo"], "rev-parse", pin["sha"] + ":a.txt") == staged


def test_y2_a_sparse_checkouts_index_is_kept(env):
    repo = env["repo"]
    commit(repo, "in/a.txt", "a\n")
    commit(repo, "out/b.txt", "b\n")
    w = _worktree(env, "wsp")
    git(w, "sparse-checkout", "set", "--cone", "in")
    write(os.path.join(w, "in", "a.txt"), "staged in the cone\n")
    git(w, "add", "in/a.txt")
    staged = git(w, "rev-parse", ":in/a.txt")
    hid, name = _to_lost(env, w)
    assert holding.forget(hid, name) == ""
    [pin] = _staged_kept(env, hid)
    assert git(repo, "rev-parse", pin["sha"] + ":in/a.txt") == staged
    assert git(repo, "show", pin["sha"] + ":out/b.txt") == "b"


def test_y2_an_index_that_cant_be_read_refuses_and_the_row_stays(env):
    w = _worktree(env, "wx")
    commit(w, "a.txt", "base\n")
    write(os.path.join(w, "a.txt"), "staged\n")
    git(w, "add", "a.txt")
    hid, name = _to_lost(env, w)
    admin = _admin(env, "wx")
    with open(os.path.join(admin, "index"), "wb") as f:
        f.write(b"DIRC not an index at all")
    why = holding.forget(hid, name)
    assert why.startswith("couldn't keep what was staged: "), why
    assert hid in [r["id"] for r in holding.lost()]
    assert open(os.path.join(admin, "locked")).read().strip() == holding.LOCK_REASON
    assert holding.forget_many([hid], {hid: name})["kept"] == {hid: why}


def test_y2_a_commit_pin_that_fails_refuses_and_a_second_press_goes_on(
    env, monkeypatch
):
    w = _worktree(env, "wp")
    commit(w, "a.txt", "base\n")
    lost = commit(w, "b.txt", "only the reflog has this\n")
    git(w, "reset", "-q", "--hard", "HEAD~1")
    hid, name = _to_lost(env, w)
    real = holding._git

    def no_reflog_pin(cwd, *args):
        if args[:1] == ("update-ref",) and "/reflog-" in args[1]:
            return subprocess.CompletedProcess(args, 1, "", "refused")
        return real(cwd, *args)

    monkeypatch.setattr(holding, "_git", no_reflog_pin)
    why = holding.forget(hid, name)
    assert why.startswith("couldn't keep its commits: "), why
    assert os.path.exists(os.path.join(_admin(env, "wp"), "locked"))
    assert hid in [r["id"] for r in holding.lost()]
    monkeypatch.setattr(holding, "_git", real)
    assert holding.forget(hid, name) == ""
    assert any(p["sha"] == lost for p in holding.kept_pins(flat=True))
    assert not os.path.exists(os.path.join(_admin(env, "wp"), "locked"))


# --- Y3: the clone search -------------------------------------------------------


def _row(env, w):
    rec, err = holding.put(w, "t", repo=env["repo"])
    assert rec and not err, err
    return next(i for i in holding.summary()["items"] if i["id"] == rec["id"])


@pytest.mark.parametrize(
    "where",
    [".venv/src/lib", "venv/src/lib", "__pycache__/odd/lib", "a/b/c/d/e/f/g/h/i/lib"],
)
def test_y3_a_clone_anywhere_but_node_modules_is_named(env, where):
    lib = _lib(env)
    w = _worktree(env, "wy")
    at = os.path.join(w, where)
    git(env["tmp"], "clone", "-q", lib, at)
    row = _row(env, w)
    assert row["clone"] and where in row["commits"], row


def test_y3_a_git_in_node_modules_says_may_hold(env):
    lib = _lib(env)
    w = _worktree(env, "wn")
    git(env["tmp"], "clone", "-q", lib, os.path.join(w, "node_modules", "lib"))
    row = _row(env, w)
    assert row["clone"]
    assert (
        row["commits"]
        == holding.K_MAY_HOLD_CLONE
        == (
            "May hold a whole clone (not all of it was searched): commits never "
            "pushed could exist only in it"
        )
    )


def test_y3_a_scoped_package_with_git_says_may_hold(env):
    w = _worktree(env, "ws")
    os.makedirs(os.path.join(w, "node_modules", "@org", "pkg", ".git"))
    assert holding._git_dirs(w)[1] is True


def test_y3_a_search_past_its_cap_says_may_hold(env, monkeypatch):
    w = _worktree(env, "wc")
    for i in range(5):
        os.makedirs(os.path.join(w, "d%d" % i))
    monkeypatch.setattr(holding, "CLONE_SEARCH_ENTRIES", 3)
    row = _row(env, w)
    assert row["clone"] and row["commits"] == holding.K_MAY_HOLD_CLONE


def test_y3_plain_folders_say_where_their_commits_are(env):
    w = _worktree(env, "wplain")
    os.makedirs(os.path.join(w, "node_modules", "pkg", "lib"))
    row = _row(env, w)
    assert not row["clone"] and row["commits"].startswith("Its commits stay in")


def test_y3_the_search_is_quick_on_a_big_node_modules_and_a_deep_tree(tmp_path):
    """200,000 files in node_modules, a clone 100 folders deep: found, in
    under a second."""
    root = tmp_path / "w"
    nm = root / "node_modules"
    for a in range(400):
        d = nm / ("pkg%d" % a) / "lib"
        d.mkdir(parents=True)
        for b in range(500):
            os.close(os.open(str(d / ("f%d.js" % b)), os.O_CREAT | os.O_WRONLY))
    deep = root
    for i in range(100):
        deep = deep / ("d%d" % i)
    (deep / "clone" / ".git").mkdir(parents=True)
    t = time.monotonic()
    found, unsure = holding._git_dirs(str(root))
    took = time.monotonic() - t
    assert took < 1.0, took
    assert [r for r, _p in found if r.endswith("d99/clone")] and not unsure


# --- the note: a kept submodule repository stays readable ----------------------


def test_a_kept_submodule_repository_can_still_be_read(env):
    repo = env["repo"]
    lib = _lib(env, "lib")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "lib")
    git(repo, "commit", "-q", "-m", "add lib")
    w = _worktree(env, "w-sub")
    git(w, "-c", "protocol.file.allow=always", "submodule", "update", "--init", "-q")
    sub = os.path.join(w, "lib")
    sub_git = git(sub, "rev-parse", "--path-format=absolute", "--git-dir")
    git(sub, "checkout", "-q", "-b", "fix")
    fix = commit(sub, "fix.txt", "a fix only this branch has\n")
    git(sub, "checkout", "-q", "--detach", "HEAD~1")
    hid, name = _to_lost(env, w)
    assert holding.forget(hid, name) == ""
    cp = subprocess.run(
        ["git", "--git-dir", sub_git, "rev-parse", "fix"],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0 and cp.stdout.strip() == fix, cp.stderr
    [note] = holding._kept_notes()
    assert list(note["core_worktrees"]) == [os.path.join(sub_git, "config")]
