"""Judge 18: an independent reader's failing tests, one per fault found at
f76eacb39 ("judge 17's rulings Z1-Z2").

Every test has its own scratch git config (``GIT_CONFIG_GLOBAL`` in
``tmp_path``: never the owner's ``~/.gitconfig``), its own MindFlock home
and its own Trash folder (tests/conftest.py). Run with ``--basetemp`` under
a short temp folder.

Faults, worst first:

1. Loses the person's work. The session menu's "Rebase and push" (POST
   /api/instances/<t>/rebase-remote -> shared_branch.rebase_remote) runs
   ``git pull --rebase`` and keeps nothing first. It refuses only uncommitted
   TRACKED changes (``status --untracked-files=no``). When the remote branch
   now tracks a file the person's checkout ignores (a ``.env`` with their own
   values), git's checkout of the new base silently overwrites it (test 1).
   On a conflict it is worse: the rebase is aborted, the answer says "the
   rebase was aborted and nothing changed", and the ``.env`` is GONE: the
   abort's reset removes a file the old HEAD does not track (test 2). This
   is the hole judge 12 found on the PR refresh (its test 6, closed there
   with ``holding.in_the_way``), still open on this route.
2. Loses the person's work. The flight "Sync" step (flight_kinds/sync.py)
   runs ``git fetch`` + ``git rebase``/``git merge`` in the worktree as a
   shell STRING through flight_driver.run_shell. It keeps nothing first
   (``_is_dirty`` does not see ignored files), so the same ``.env`` is
   overwritten (test 3).
3. Breaks Z1a's claim ("every git call MindFlock makes runs with pinned
   settings ... --no-prune on every fetch/pull"). Shell-string git is
   invisible to the AST scan in test_git_pins: run_shell's env is
   ``os.environ`` plus three GIT_* prompts, no ``safe_env``; so the Sync
   step's rebase recurses into submodules under a person's
   ``submodule.recurse=true`` and may auto-gc (test 4). The dev checkout's
   self-update script (dev_update.install_lines, spawned by
   self_update._spawn with the server's plain env) runs ``git fetch --quiet
   origin`` with no ``--no-prune``: a person's ``fetch.prune=true`` deletes
   the remote-tracking ref that is the only local name of a teammate's
   deleted branch, exactly what SAFE_CONFIG's own table calls a loss
   (test 5).
4. Moves a branch of the person's without a pin (W3). ``rebase.updateRefs``
   is in neither SAFE_CONFIG nor NOT_PINNED. With it set (git 2.38+), "Rebase
   and push" also moves every other local branch that points into the
   rebased range, e.g. the person's own ``my-backup``: its old tip is then on
   no ref and no refs/mindflock pin (test 6).

Controls (green): the same rebase with a remote that never tracks .env
keeps it; without fetch.prune the update keeps the ref; without
rebase.updateRefs the branch stays. The same keep-less merge also runs in a
team run's lead worktree (git_merge.merge_branch): not tested here.
"""

from __future__ import annotations

import os
import subprocess

import pytest


# --------------------------------------------------------------------------- #
# scratch world
# --------------------------------------------------------------------------- #
def _git(cwd, *args, check=True, env=None):
    cp = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env
    )
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as f:
        f.write(text)


def _read(path):
    try:
        with open(str(path)) as f:
            return f.read()
    except OSError:
        return None


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A person's git config (scratch), a MindFlock home, an origin and a
    clone of it (``work``) on ``main``."""
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text(
        "[user]\n\tname = t\n\temail = t@example.com\n"
        "[init]\n\tdefaultBranch = main\n"
        "[maintenance]\n\tautoDetach = false\n[gc]\n\tautoDetach = false\n"
    )
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(k, raising=False)
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    _git(origin, "config", "receive.denyCurrentBranch", "ignore")
    _write(origin / "a.txt", "a\n")
    _write(origin / ".gitignore", ".env\n")
    _git(origin, "add", ".")
    _git(origin, "commit", "-q", "-m", "init")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    return {"tmp": tmp_path, "gcfg": gcfg, "origin": origin, "work": work}


def _person_sets(w, *lines):
    with open(str(w["gcfg"]), "a") as f:
        f.write("".join(lines))


def _kept_anywhere(repo, text):
    """Whether a blob with exactly ``text`` is reachable from any ref of
    ``repo`` (a keep MindFlock made, under refs/mindflock, would be)."""
    blob = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "--stdin"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    objs = _git(repo, "rev-list", "--all", "--objects")
    return any(line.split(" ")[0] == blob for line in objs.splitlines())


def _upstream_tracks_env(w, also_conflict=False):
    """The remote's main now force-adds a ``.env`` template (and, with
    ``also_conflict``, changes a.txt the person changed too)."""
    o = w["origin"]
    _write(o / ".env", "TOKEN=\n")
    _git(o, "add", "-f", ".env")
    if also_conflict:
        _write(o / "a.txt", "upstream\n")
        _git(o, "add", "a.txt")
    _git(o, "commit", "-q", "-m", "add a .env template")


MINE = "TOKEN=the-persons-own-secret\n"


# --------------------------------------------------------------------------- #
# 1-2. Rebase and push overwrites / deletes an ignored file, nothing kept
# --------------------------------------------------------------------------- #
def test_1_rebase_and_push_never_overwrites_an_ignored_file_unkept(world):
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / ".env", MINE)  # ignored here: the person's own values
    _write(work / "b.txt", "b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "the session's work")
    _upstream_tracks_env(w)

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 200, body
    assert _read(work / ".env") == MINE or _kept_anywhere(work, MINE), (
        "Rebase and push answered %r; the person's ignored .env now reads %r "
        "and its old bytes are in no commit, no ref, no folder"
        % (body, _read(work / ".env"))
    )


def test_2_rebase_and_push_conflict_says_nothing_changed_yet_the_env_is_gone(
    world,
):
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / ".env", MINE)
    _write(work / "a.txt", "mine\n")
    _git(work, "commit", "-q", "-am", "the session's change to a.txt")
    _upstream_tracks_env(w, also_conflict=True)

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 409, body
    assert "nothing changed" in body.get("error", "")
    assert _read(work / ".env") == MINE or _kept_anywhere(work, MINE), (
        "the answer said %r, but the person's ignored .env is %s and its "
        "bytes are nowhere"
        % (
            body["error"],
            "gone" if _read(work / ".env") is None else repr(_read(work / ".env")),
        )
    )


def test_control_1_an_ignored_file_the_remote_does_not_track_stays(world):
    """Control: the same rebase with a remote that never tracks .env."""
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / ".env", MINE)
    _write(work / "b.txt", "b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "the session's work")
    _write(w["origin"] / "u.txt", "u\n")
    _git(w["origin"], "add", "u.txt")
    _git(w["origin"], "commit", "-q", "-m", "upstream")

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 200, body
    assert _read(work / ".env") == MINE


# --------------------------------------------------------------------------- #
# 3-4. The flight Sync step: no keep, and no pins (a shell string)
# --------------------------------------------------------------------------- #
def _run_sync_step(w, monkeypatch, how="rebase"):
    """flight_kinds.sync._start on ``work`` with run_shell made synchronous
    (the same env run_shell builds: os.environ + MINDFLOCK_* + env_extra).
    Returns that env."""
    from backend.providers import tree_guard
    from backend.web.core import flight_driver
    from backend.web.core.flight_kinds import sync

    folder = str(w["work"])
    seen = {}

    def run_shell(flight, step, cmd, timeout, cwd, env_extra=None, **_kw):
        env = dict(os.environ)
        env["MINDFLOCK_FLIGHT"] = flight["id"]
        env["MINDFLOCK_SESSION_TITLE"] = flight["session"]
        env.update({str(k): str(v) for k, v in (env_extra or {}).items()})
        cp = subprocess.run(
            ["/bin/sh", "-c", cmd],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        seen.update(cmd=cmd, env=env, out=cp.stdout + cp.stderr, rc=cp.returncode)

    monkeypatch.setattr(flight_driver, "worktree_of", lambda flight: folder)
    monkeypatch.setattr(flight_driver, "run_shell", run_shell)
    monkeypatch.setattr(tree_guard, "untrusted", lambda **_kw: False)
    flight = {"id": "f-j18", "session": "s-j18"}
    step = {"id": "st", "config": {"with": "main", "how": how, "fetch": True}}
    sync._start(flight, step)
    assert "cmd" in seen, "the Sync step started no job"
    return seen


@pytest.mark.parametrize("how", ["rebase", "merge"])
def test_3_the_sync_step_never_overwrites_an_ignored_file_unkept(
    world, monkeypatch, how
):
    w = world
    work = w["work"]
    _git(work, "checkout", "-q", "-b", "feature")
    _write(work / ".env", MINE)
    _write(work / "b.txt", "b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "the session's work")
    _upstream_tracks_env(w)

    job = _run_sync_step(w, monkeypatch, how)

    assert job["rc"] == 0, job["out"]
    assert _read(work / ".env") == MINE or _kept_anywhere(work, MINE), (
        "the Sync step (%s) ran %r; the ignored .env now reads %r and the "
        "person's bytes are nowhere" % (how, job["cmd"], _read(work / ".env"))
    )


def test_4_the_sync_steps_git_runs_with_the_pinned_settings(world, monkeypatch):
    w = world
    work = w["work"]
    _git(work, "checkout", "-q", "-b", "feature")
    _person_sets(w, "[submodule]\n\trecurse = true\n[gc]\n\tauto = 1\n")

    job = _run_sync_step(w, monkeypatch)

    # What the step's git sees for the settings SAFE_CONFIG says it pins.
    got = {
        k: _git(work, "config", "--get", k, check=False, env=job["env"])
        for k in ("submodule.recurse", "gc.auto")
    }
    assert got == {"submodule.recurse": "false", "gc.auto": "0"}, (
        "the Sync step's script %r runs git with the person's own %r: "
        "run_shell's env carries no gitutil.safe_env, and the scan in "
        "test_git_pins cannot see a shell string" % (job["cmd"], got)
    )


# --------------------------------------------------------------------------- #
# 5. The dev checkout's self-update fetch prunes under fetch.prune=true
# --------------------------------------------------------------------------- #
def test_5_the_dev_update_fetch_never_prunes_a_remote_tracking_ref(world):
    _dev_update_fetch(world, prune=True)


def test_control_5_without_fetch_prune_the_ref_stays(world):
    _dev_update_fetch(world, prune=False)


def _dev_update_fetch(world, prune):
    from backend.web.core import dev_update

    w = world
    o, work = w["origin"], w["work"]
    _git(o, "checkout", "-q", "-b", "teammate")
    _write(o / "t.txt", "a teammate's only copy here\n")
    _git(o, "add", "t.txt")
    _git(o, "commit", "-q", "-m", "teammate work")
    tip = _git(o, "rev-parse", "HEAD")
    _git(o, "checkout", "-q", "main")
    _git(work, "fetch", "-q", "origin")
    assert _git(work, "rev-parse", "origin/teammate") == tip
    _git(o, "branch", "-D", "teammate")  # deleted on the server
    if prune:
        _person_sets(w, "[fetch]\n\tprune = true\n")

    head = _git(work, "rev-parse", "HEAD")
    st = {"checkout": str(work), "branch": "main", "remote": "origin"}
    script = "\n".join(
        [
            "LOG=%s" % (w["tmp"] / "update.log"),
            "PREV=%s" % head,
            "COMMIT=%s" % head,
            *dev_update.install_lines(st, None),
            'exit "$code"',
        ]
    )
    # self_update._spawn runs the script with the server's own environment.
    cp = subprocess.run(["/bin/sh", "-c", script], capture_output=True, text=True)
    assert cp.returncode == 0, (cp.stdout, cp.stderr, _read(w["tmp"] / "update.log"))

    held = _git(work, "for-each-ref", "--contains", tip, "--format=%(refname)")
    assert held, (
        "the update's `git fetch --quiet origin` pruned refs/remotes/origin/"
        "teammate under the person's fetch.prune=true: the teammate's commit "
        "%s is on no ref (SAFE_CONFIG's own table calls this a loss; the "
        "script has no --no-prune and no safe_env)" % tip[:10]
    )


# --------------------------------------------------------------------------- #
# 6. rebase.updateRefs: Rebase and push moves the person's other branch
# --------------------------------------------------------------------------- #
def test_6_rebase_and_push_never_moves_another_branch_unpinned(world):
    _rebase_with_a_backup_branch(world, update_refs=True)


def test_control_6_without_update_refs_the_branch_stays(world):
    _rebase_with_a_backup_branch(world, update_refs=False)


def _rebase_with_a_backup_branch(world, update_refs):
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / "b.txt", "b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "the person's work")
    _git(work, "branch", "my-backup")  # the person's own safety branch
    old = _git(work, "rev-parse", "my-backup")
    _write(w["origin"] / "u.txt", "u\n")
    _git(w["origin"], "add", "u.txt")
    _git(w["origin"], "commit", "-q", "-m", "upstream")
    if update_refs:
        _person_sets(w, "[rebase]\n\tupdateRefs = true\n")

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 200, body
    now = _git(work, "rev-parse", "my-backup")
    holders = _git(work, "for-each-ref", "--contains", old, "--format=%(refname)")
    assert now == old or holders, (
        "Rebase and push moved the person's branch my-backup %s -> %s "
        "(rebase.updateRefs, in neither SAFE_CONFIG nor NOT_PINNED); the old "
        "tip is on no ref and no refs/mindflock pin" % (old[:10], now[:10])
    )
