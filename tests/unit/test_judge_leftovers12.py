"""Judge 12 (282d37d39, "Empty never destroys a commit; judge 11's seven"):
each test is one fault, written to FAIL on that commit and to pass once it
is fixed. No app code is changed here.

The promise under test: no press deletes or overwrites a person's bytes in
place; whatever is overwritten is kept first; Empty is the one real delete
and never destroys a commit; nothing MindFlock does ends something not its
own.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy: its own MINDFLOCK_HOME, its own
holding folder). Nothing here talks to tmux.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from backend.web.core import holding
from tests.unit.test_finished_tidy import (  # noqa: F401
    commit,
    env,
    git,
)


@pytest.fixture
def scratch(env, tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(tmp_path / "assistant"))
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    return env


def _worktree(env, name, branch):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch, path)
    return path


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


# ------------------------------------------- 1. Rewind overwrites an ignored file


def test_rewind_never_overwrites_an_ignored_file_unkept(scratch, monkeypatch):
    """Rewind keeps the worktree first (``holding.keep_worktree``: ``git add
    -A`` through a private index — ignored files are NOT kept), then runs
    ``git reset --hard <checkpoint>``. reset --hard overwrites an untracked
    file that is in the way of a file tracked at the target, ignored or
    not. So a ``.env`` that was tracked at the checkpoint (a template the
    project once committed), untracked and ignored since, and now holding
    the person's real secrets, is overwritten with the old template — and
    is in no kept commit. The person's bytes are gone without a word."""
    from backend.web.core import flight_driver as _driver
    from backend.web.core import flights as _flights
    from backend.web.core.flight_kinds import checkpoint

    env = scratch
    w = _worktree(env, "w-rewind", "u/rewind")
    sha = commit(w, ".env", "API_KEY=changeme\n")  # the checkpoint
    # After the checkpoint: .env leaves git, is ignored, and gets real data.
    git(w, "rm", "-q", "--cached", ".env")
    _write(os.path.join(w, ".gitignore"), ".env\n")
    git(w, "add", ".gitignore")
    git(w, "commit", "-q", "-m", "stop tracking .env")
    _write(os.path.join(w, ".env"), "API_KEY=the-real-secret\n")

    flight = {
        "id": "f1",
        "session": "s-rewind",
        "steps": [{"id": "cp"}, {"id": "next"}],
        "step_states": {"cp": {"detail": {"sha": sha, "stash": ""}}},
    }
    monkeypatch.setattr(_flights, "_airborne", lambda f: None)
    monkeypatch.setattr(_flights, "mutate", lambda fid, fn: flight)
    monkeypatch.setattr(_flights, "get", lambda fid: flight)
    monkeypatch.setattr(
        _driver, "_session_obs", lambda f, now, x: {"folder": w, "activity": "idle"}
    )
    try:
        checkpoint.rewind(flight, flight["steps"][0], {})
    except _flights.FlightError:
        pass  # refusing is fine: then nothing may have changed
    now = _read(os.path.join(w, ".env"))
    kept_somewhere = "the-real-secret" in git(
        env["repo"], "log", "--all", "-p", "--format=", "--", ".env"
    )
    assert now == "API_KEY=the-real-secret\n" or kept_somewhere, (
        "Rewind overwrote the ignored .env (now %r) and kept no copy" % now
    )


# ------------------------- 2. a full clone's worktree outside it, emptied with it


def test_empty_of_a_clone_never_takes_a_checkout_that_lives_outside_it(scratch):
    """A session on a clone (a provisioned PR clone): its agent ran ``git
    worktree add ../elsewhere`` — a second checkout whose git folder is
    ``<clone>/.git/worktrees/alt`` but whose files live OUTSIDE the clone.
    The person works there: a commit on ``alt``, a file staged.

    Delete puts the clone away (``holding.put`` moves it whole — git is
    told nothing about the checkout outside it, which now points at a
    folder that is gone: ``fatal: not a git repository``). Empty then
    deletes the clone's ``.git``: keep_commits copies the commits into
    ``held/.kept.git`` as bare shas, but the outside checkout is no
    longer a git checkout at all — its branch name, its index (the staged
    file's only copy in git), its HEAD are gone. Something not the
    session's own was ended, and a person's staged work went with it."""
    env = scratch
    base = os.path.dirname(env["repo"])
    clone = os.path.join(base, "ws", "pr-clone")
    os.makedirs(os.path.dirname(clone))
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    alt = os.path.join(base, "elsewhere", "alt")
    git(clone, "worktree", "add", "-q", "-b", "alt", alt)
    commit(alt, "mine.txt", "the person's commit\n")
    _write(os.path.join(alt, "staged.txt"), "staged, never committed\n")
    git(alt, "add", "staged.txt")

    rec, err = holding.put(clone, "the person deleted the session", kind="deleted")
    if rec is None:
        return  # refusing to move it is fine
    broken_while_held = subprocess.run(
        ["git", "-C", alt, "status", "--porcelain"], capture_output=True, text=True
    ).returncode
    holding.empty(rec["id"])
    st = subprocess.run(
        ["git", "-C", alt, "diff", "--cached", "--name-only"],
        capture_output=True,
        text=True,
    )
    assert st.returncode == 0 and "staged.txt" in st.stdout, (
        "the checkout at %s (outside the clone) is no longer a git checkout "
        "after Empty (rc %d: %s); while held it already failed (rc %d)"
        % (alt, st.returncode, st.stderr.strip(), broken_while_held)
    )


# ------------------------------------------------ helpers for the clone tests


def _origin(base, branches=()):
    """A plain repository to clone from (a local stand-in for GitHub), with
    a few commits on main and one commit on each of ``branches``."""
    o = os.path.join(base, "origin")
    os.makedirs(o)
    git(o, "init", "-q", "-b", "main")
    git(o, "config", "uploadpack.allowFilter", "true")
    for i in range(3):
        commit(o, "f%d.txt" % i, "content %d\n" % i)
    for b in branches:
        git(o, "checkout", "-q", "-b", b, "main")
        commit(o, b + ".txt", b + "\n")
    git(o, "checkout", "-q", "main")
    return o


def _clone(env, origin, name, *flags):
    clone = os.path.join(str(env["home"]), "workspaces", name)
    os.makedirs(os.path.dirname(clone), exist_ok=True)
    subprocess.run(
        ["git", "clone", "-q", *flags, "file://" + origin, clone], check=True
    )
    commit(clone, "agent.txt", "the agent's work\n")
    return clone


# ------------------------------------------ 3. a PR clone can never be emptied


def test_a_blobless_pr_clone_can_be_emptied(scratch):
    """Every PR session's clone is blobless (pr_provisioner._clone: ``git
    clone --filter=blob:none``). Put away, its Empty runs keep_commits,
    which fetches every commit the clone names into ``held/.kept.git``
    through ``upload-pack`` — and upload-pack in a partial clone can't
    send the blobs it never had ("lazy fetching disabled ... possible
    repository corruption on the remote side"). Empty refuses, every time,
    whether the remote is reachable or not: the row sits in Left over for
    ever and the one press that frees it says the repository may be
    corrupt. The owner: "i hate how much junk i am seeing"."""
    env = scratch
    base = os.path.dirname(env["repo"])
    o = _origin(base, branches=("feat-a",))
    clone = _clone(env, o, "pr-1", "--filter=blob:none", "--no-tags")
    assert git(clone, "config", "remote.origin.promisor") == "true"
    rec, err = holding.put(clone, "the person deleted the session", kind="deleted")
    assert rec and not err, err
    freed, why = holding.empty(rec["id"])
    assert not why, "the PR clone can't be emptied: %s" % why[:300]


# --------------- 4. Empty of a clone makes a kept row per remote branch, unsaid


def test_empty_of_a_clone_keeps_no_more_rows_than_the_dialog_said(scratch):
    """A clone (a provisioned ticket or PR clone) with one commit of the
    agent's, of a remote with three other branches. The Empty dialog says
    "1 commit on no branch is kept under Commits kept" (keep_count: what
    the clone's remotes don't have). But keep_commits keeps every tip of
    every ref the clone has — ``refs/remotes/origin/*`` included — into
    ``held/.kept.git``, where no branch holds anything: four rows land
    under Commits kept, three of them just the remote's own branches. A
    real PR clone of a repository with 300 branches leaves 300 rows (and a
    copy of the whole history) per Empty, each to be Dropped by hand."""
    env = scratch
    base = os.path.dirname(env["repo"])
    o = _origin(base, branches=("feat-a", "feat-b", "feat-c"))
    clone = _clone(env, o, "ticket-1")
    rec, err = holding.put(clone, "the person deleted the session", kind="deleted")
    assert rec and not err, err
    # Rewritten for today (round 20, the lead's ruling): there is no count
    # and no keep_commits copy into held/.kept.git. Move to Trash takes the
    # clone whole, by one rename: it adds no Commits kept row at all (a
    # clone has no pin), and the agent's commit is in the Trash's copy with
    # the remote's branches as they were.
    agent = git(rec["folder"], "rev-parse", "HEAD")
    before = len(holding.kept_pins())
    freed, why = holding.empty(rec["id"])
    assert freed and not why, why
    rows = holding.kept_pins()[before:]
    assert rows == [], [r["words"] for r in rows]
    there = _in_trash("ticket-1")
    assert git(there, "rev-parse", "HEAD") == agent
    assert git(there, "cat-file", "-t", agent) == "commit"


def _in_trash(name):
    """The folder named ``name`` in this test's own Trash (tests/conftest.py
    names one: never the owner's)."""
    import glob

    root = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files")
    found = sorted(glob.glob(os.path.join(root, glob.escape(name) + "*")))
    assert found, "%s is not in the Trash (%s)" % (name, os.listdir(root))
    return found[-1]


# ------------------ 5. Drop trusts a stale remote-tracking ref, then git prunes it


def test_drop_never_says_nothing_goes_when_only_a_stale_remote_ref_holds_it(
    scratch,
):
    """A session's branch was pushed, then deleted on the server (a PR
    closed unmerged). Locally ``refs/remotes/origin/u/gone`` still names
    its commit until the next ``git fetch --prune`` — which MindFlock runs
    itself (worktree_git.fetch_branches). The folder is put away, its
    local branch deleted (a ref "other than it" held the tip), and
    emptied: keep_commits keeps the commit (it trusts only branches and
    tags). Under Commits kept the row then says "Its commit is held
    elsewhere too: a Drop takes nothing" (``_pin_only`` stops at
    ``--glob=refs/*``, remote-tracking refs included). The person Drops it
    (seen=0); MindFlock's own fetch --prune takes the stale ref; the
    commit is on no ref at all."""
    from backend.session.git import worktree_git

    env = scratch
    repo = env["repo"]
    base = os.path.dirname(repo)
    srv = os.path.join(base, "server.git")
    subprocess.run(["git", "init", "-q", "--bare", srv], check=True)
    git(repo, "remote", "add", "origin", srv)
    git(repo, "push", "-q", "origin", "main")
    w = _worktree(env, "w-gone", "u/gone")
    c = commit(w, "work.txt", "the session's only work\n")
    git(w, "push", "-q", "origin", "u/gone")
    git(srv, "branch", "-D", "u/gone")  # the server deleted it

    rec, err = holding.put(w, "the person deleted the session", repo=repo)
    assert rec and not err, err
    git(repo, "branch", "-D", "u/gone")  # origin/u/gone "held the tip"
    freed, why = holding.empty(rec["id"])
    assert not why, why
    # Rewritten for today (round 20, the lead's ruling): the row no longer
    # says "held elsewhere too: a Drop takes nothing" about a commit a stale
    # remote-tracking ref holds. Move to Trash keeps the pin (listed under
    # Commits kept), and its words count the commit as one only this pin
    # holds; the Drop, pressed against those words, takes just what they
    # named (the objects stay until git's own gc).
    row = [p for p in holding.kept_pins() if p["sha"] == c]
    assert row, "Move to Trash keeps the pin of the commit"
    assert row[0]["only"] >= 1, row[0]["words"]
    assert "only this pin holds" in row[0]["words"], row[0]["words"]
    assert "nothing" not in row[0]["words"], row[0]["words"]
    assert holding.drop_kept_pin(row[0]["ref"], seen=row[0]["only"]) == ""
    worktree_git.fetch_branches(repo)
    assert git(repo, "cat-file", "-t", c) == "commit"


# --------------------- 6. a PR refresh overwrites an ignored file, nothing kept


def test_a_pr_refresh_never_overwrites_an_ignored_file_unkept(scratch):
    """The same hole on the PR route: a PR checkout whose ``.env`` is
    ignored there holds the person's own values. The PR moves on, and its
    new head force-adds a ``.env`` template. The refresh
    (``_checkout_pr_head``) asks ``holding.needs_keep`` — ``git status``
    without ignored files: clean, and HEAD is in the new head's history,
    so nothing is kept — then ``checkout -B`` and ``reset --hard``, both
    of which overwrite an ignored file in the way. The person's ``.env``
    is gone, in no kept commit."""
    import asyncio
    from types import SimpleNamespace

    from backend.ticket_ingestion.pr_provisioner import PRProvisioner

    env = scratch
    base = os.path.dirname(env["repo"])
    o = _origin(base)
    commit(o, ".gitignore", ".env\n")
    clone = os.path.join(base, "pr-7")
    subprocess.run(["git", "clone", "-q", "file://" + o, clone], check=True)
    git(clone, "checkout", "-q", "-b", "pr-branch")
    _write(os.path.join(clone, ".env"), "TOKEN=the-persons-own\n")
    # The PR moves on: its new head force-adds a template .env.
    git(o, "checkout", "-q", "-b", "pr-branch")
    _write(os.path.join(o, ".env"), "TOKEN=\n")
    git(o, "add", "-f", ".env")
    git(o, "commit", "-q", "-m", "add a .env template")
    head = git(o, "rev-parse", "HEAD")
    git(o, "update-ref", "refs/pull/7/head", head)
    git(o, "checkout", "-q", "main")

    pr = SimpleNamespace(number=7, head_ref="pr-branch", head_sha=head)
    try:
        asyncio.run(PRProvisioner(None)._checkout_pr_head(pr, Path(clone)))
    except Exception:  # noqa: BLE001 — refusing is fine: nothing changed then
        pass
    now = _read(os.path.join(clone, ".env"))
    kept = "the-persons-own" in git(clone, "log", "--all", "-p", "--format=")
    assert now == "TOKEN=the-persons-own\n" or kept, (
        "the PR refresh overwrote the ignored .env (now %r) and kept no copy" % now
    )


# ----------------------- 7. held/.kept.git: unlisted bytes no press ever frees


def _du(path):
    total = 0
    for d, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(d, f)).st_size
            except OSError:
                pass
    return total


def test_the_holding_folders_kept_commits_are_counted_and_can_be_freed(scratch):
    """Empty of a clone fetches its history into ``held/.kept.git``
    (MindFlock's own bare repository, in the holding folder). The list
    never counts it: after the Empty, Left over says the holding folder
    holds 0 bytes while ``.kept.git`` holds the clone's objects. And
    dropping every row under Commits kept frees none of it: Drop deletes
    the ref only; nothing ever prunes or gc's ``.kept.git``. With real
    clones that is a full copy of each emptied repository's history,
    growing for ever, out of sight. "Empty · frees X" is not true of the
    disk."""
    env = scratch
    base = os.path.dirname(env["repo"])
    o = _origin(base)
    clone = _clone(env, o, "ticket-2")
    _write(os.path.join(clone, "big.bin"), os.urandom(200_000).hex())
    git(clone, "add", "big.bin")
    git(clone, "commit", "-q", "-m", "a big file")
    rec, err = holding.put(clone, "the person deleted the session", kind="deleted")
    assert rec and not err, err
    freed, why = holding.empty(rec["id"])
    assert not why, why
    for p in holding.kept_pins():
        assert holding.drop_kept_pin(p["ref"], seen=max(0, p["only"])) == ""
    assert not holding.kept_pins()
    kept_git = os.path.join(holding.root(), holding.KEPT_REPO)
    left = _du(kept_git) if os.path.isdir(kept_git) else 0
    listed = holding.summary()["bytes"]
    assert left < 100_000 or listed >= left, (
        "every kept row dropped, yet %s holds %d bytes the list doesn't name "
        "(it says %d)" % (kept_git, left, listed)
    )


# ------------------- 8. another repository's objects live in the emptied clone


def test_empty_never_deletes_objects_another_repository_borrows(scratch):
    """``git clone --shared`` (or ``--reference``) from a MindFlock clone
    makes a second repository OUTSIDE it whose objects live in the
    clone's ``.git/objects`` (``objects/info/alternates`` names it). Empty
    of the clone checks nothing pointing in: it deletes those objects, and
    the outside repository — a person's, with a commit of their own on top
    — can no longer read its own history (``git log`` fails: bad object).
    Nothing of it was kept: keep_commits only looks inside the folder."""
    env = scratch
    base = os.path.dirname(env["repo"])
    o = _origin(base)
    clone = _clone(env, o, "ticket-3")
    mine = os.path.join(base, "my-experiment")
    subprocess.run(["git", "clone", "-q", "--shared", clone, mine], check=True)
    commit(mine, "mine.txt", "the person's own commit\n")
    assert git(mine, "log", "--oneline").count("\n") >= 3

    # Rewritten for today (round 20, the lead's ruling): there is no Empty
    # that deletes objects. Move to Trash takes the clone whole, by one
    # rename: the objects the outside repository borrows are in the Trash's
    # copy, not deleted. Read through that copy (as a Put Back from the
    # Trash would have them again), the outside repository's whole history,
    # the person's own commit on top, is there.
    rec, err = holding.put(clone, "the person deleted the session", kind="deleted")
    assert rec and not err, err
    freed, why = holding.empty(rec["id"])
    assert freed and not why, why
    objects = os.path.join(_in_trash("ticket-3"), ".git", "objects")
    cp = subprocess.run(
        ["git", "-C", mine, "log", "--oneline"],
        capture_output=True,
        text=True,
        env=dict(os.environ, GIT_ALTERNATE_OBJECT_DIRECTORIES=objects),
    )
    assert cp.returncode == 0 and cp.stdout.count("\n") >= 3, (
        "the repository at %s borrowed its objects from the emptied clone and "
        "can't read its own history now: %s" % (mine, cp.stderr.strip()[:200])
    )
