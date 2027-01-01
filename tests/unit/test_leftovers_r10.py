"""The owner's rulings after judge 10, each pinned on a real repository:

* R5 — what an Empty would lose is read from the held folder itself: every
  git folder in it (a nested full clone, a detached HEAD, a stash, a merge
  stopped half way) counts, and says where.
* R6 — a pin Put back keeps is listed, and its Drop names what goes and
  refuses when more would go than the dialog said.
* R7 — no ``flock``, no move: the threads alone don't keep another server
  out, so Put refuses rather than run on a thread lock.
* R1 — uninstall, the one delete in place that stays (the person's own),
  says it deletes and names the holding folder.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from backend.web.core import holding

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401


def _clone(src, dst):
    subprocess.run(["git", "clone", "-q", src, dst], check=True)
    git(dst, "config", "user.email", "t@example.invalid")
    git(dst, "config", "user.name", "t")


# --- R5: counted from the folder itself -------------------------------------


def test_a_nested_clones_own_commit_is_counted_and_named(env):
    top = os.path.join(str(env["tmp"]), "proj")
    os.makedirs(top)
    write(os.path.join(top, "notes.md"), "mine\n")
    _clone(env["repo"], os.path.join(top, "lib"))
    commit(os.path.join(top, "lib"), "a.txt", "work nobody pushed\n")
    got = holding.only_here(top)
    assert got["n"] == 1 and ("lib", 1) in got["where"], got
    assert "lib" in got["words"]


def test_a_detached_head_and_a_stash_are_counted(env):
    path = os.path.join(str(env["tmp"]), "c")
    _clone(env["repo"], path)
    assert holding.only_here(path)["n"] == 0
    commit(path, "b.txt", "one\n")
    git(path, "checkout", "-q", "--detach")
    git(path, "branch", "-q", "-D", "main")
    assert holding.only_here(path)["n"] == 1
    write(os.path.join(path, "b.txt"), "changed, then stashed\n")
    git(path, "stash", "-q")
    write(os.path.join(path, "b.txt"), "changed again, stashed again\n")
    git(path, "stash", "-q")
    got = holding.only_here(path)
    # Each stash entry counts once, the older one too (it is in refs/stash's
    # log only): 1 + 1 + 1. Not its index commit: two stashes in one second
    # share that object and a second apart they don't, so the count a
    # person saw was 4 or 5 by the clock (the flake was the product's).
    assert got["n"] == 3, got


def test_a_stash_counts_once_whatever_the_clock(env, monkeypatch):
    path = os.path.join(str(env["tmp"]), "s")
    _clone(env["repo"], path)
    for k, when in enumerate(("2026-01-01T10:00:00", "2026-01-01T10:00:07")):
        monkeypatch.setenv("GIT_COMMITTER_DATE", when)
        monkeypatch.setenv("GIT_AUTHOR_DATE", when)
        write(os.path.join(path, "b.txt"), "stash %d\n" % k)
        write(os.path.join(path, "new-%d.txt" % k), "untracked\n")
        git(path, "add", "b.txt")  # staged: an index commit of its own
        git(path, "stash", "-q", "--include-untracked")
    # Two stash entries, each with an index and an untracked commit.
    assert holding.only_here(path)["n"] == 2


def test_a_merge_stopped_half_way_counts_what_it_needs(env):
    path = os.path.join(str(env["tmp"]), "m")
    _clone(env["repo"], path)
    git(path, "checkout", "-q", "-b", "side")
    side = commit(path, "f.txt", "side\n")
    git(path, "checkout", "-q", "main")
    commit(path, "f.txt", "main\n")
    git(path, "branch", "-q", "-D", "side")
    subprocess.run(
        ["git", "-C", path, "merge", "-q", side],
        capture_output=True,
    )
    assert os.path.exists(os.path.join(path, ".git", "MERGE_HEAD"))
    # main's own commit and the side commit only MERGE_HEAD names.
    assert holding.only_here(path)["n"] == 2


# --- R6: a kept pin, listed and dropped ------------------------------------


def _kept_pin(env):
    path = os.path.join(str(env["tmp"]), "back")
    git(env["repo"], "worktree", "add", "-q", "-b", "u/k", path, "main")
    sha = commit(path, "k.txt", "kept\n")
    git(path, "checkout", "-q", "--detach")
    git(env["repo"], "branch", "-q", "-D", "u/k")
    ref = holding.PIN_PREFIX + "kept-test"
    git(env["repo"], "update-ref", ref, sha)
    git(path, "checkout", "-q", "main~0")
    holding._save_kept_pins(
        [
            {
                "ref": ref,
                "repo": env["repo"],
                "sha": sha,
                "path": path,
                "title": "w-k",
                "at": time.time(),
            }
        ]
    )
    return ref, sha


def _ref_exists(repo, ref):
    cp = subprocess.run(
        ["git", "-C", repo, "rev-parse", "--verify", "-q", ref], capture_output=True
    )
    return cp.returncode == 0


def test_a_kept_pin_is_listed_with_what_a_drop_takes(env):
    ref, _sha = _kept_pin(env)
    pins = holding.summary()["kept_pins"]
    assert [p["ref"] for p in pins] == [ref]
    assert pins[0]["only"] == 1 and "1 commit only this pin holds" in pins[0]["words"]
    assert holding.pins().get(ref) == "kept"


def test_a_drop_refuses_when_more_would_go_than_the_dialog_said(env):
    ref, _sha = _kept_pin(env)
    why = holding.drop_kept_pin(ref, seen=0)
    assert "more than the dialog said" in why
    assert _ref_exists(env["repo"], ref) and holding.kept_pins()
    assert holding.drop_kept_pin(ref, seen=1) == ""
    assert not _ref_exists(env["repo"], ref) and holding.kept_pins() == []


def test_a_drop_takes_only_a_pin_put_back_kept(env):
    ref = holding.PIN_PREFIX + "someone-elses"
    git(env["repo"], "update-ref", ref, "main")
    assert holding.drop_kept_pin(ref, seen=5) == holding.K_NO_PIN
    assert _ref_exists(env["repo"], ref)


def test_the_route_asks_for_the_count_the_dialog_named(env):
    from fastapi.testclient import TestClient

    from backend.web.server import app

    ref, _sha = _kept_pin(env)
    assert (
        TestClient(app)
        .post("/api/leftovers/drop-pin", json={"ref": ref, "seen": 1})
        .status_code
        == 403
    )  # owner-only
    c = TestClient(app, client=("127.0.0.1", 50000), headers={"host": "127.0.0.1"})
    assert c.post("/api/leftovers/drop-pin", json={"ref": ref}).status_code == 400
    r = c.post("/api/leftovers/drop-pin", json={"ref": ref, "seen": 0})
    assert r.status_code == 409 and "more than" in r.json()["error"]
    r = c.post("/api/leftovers/drop-pin", json={"ref": ref, "seen": 1})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert not _ref_exists(env["repo"], ref)


# --- R7: no flock, no move ------------------------------------------------------


def test_no_lock_file_lock_means_nothing_moves(env, monkeypatch):
    from backend import compat

    path = os.path.join(str(env["tmp"]), "notes")
    write(os.path.join(path, "a.md"), "mine\n")

    def no_flock(fd, how):
        raise OSError(37, "No locks available")

    real = compat.flock
    monkeypatch.setattr(compat, "flock", no_flock)
    rec, err = holding.put(path, "a test")
    assert rec is None and "lock" in err.lower(), err
    assert open(os.path.join(path, "a.md")).read() == "mine\n"
    n, why = holding.empty("nothing-there")
    assert n == 0 and "lock" in why.lower()
    # The thread lock was given back: the next caller isn't stuck.
    monkeypatch.setattr(compat, "flock", real)
    rec, err = holding.put(path, "a test")
    assert err == "" and rec and os.path.isdir(rec["folder"])


# --- R1: the one delete that stays says so ----------------------------------------


def test_uninstall_says_it_deletes_and_names_the_holding_folder():
    out = subprocess.run(
        [sys.executable, "-m", "backend.cli", "uninstall", "--help"],
        capture_output=True,
        text=True,
        env=dict(os.environ, COLUMNS="400"),
        timeout=120,
    ).stdout
    flat = " ".join(out.split())
    assert "DELETED, not put away in the holding folder" in flat, flat
    assert "~/.mindflock/held" in flat


@pytest.mark.parametrize("purge", [False, True])
def test_uninstall_names_the_holding_folder_in_its_plan(
    env, purge, monkeypatch, capsys
):
    from backend import cli
    from backend import uninstall as u

    held = holding.root()
    os.makedirs(os.path.join(held, "x1"), exist_ok=True)
    monkeypatch.setattr(u, "server_is_running", lambda *a, **k: False)
    args = ["uninstall", "--dry-run"] + (["--purge"] if purge else [])
    try:
        cli.main(args)
    except SystemExit:
        pass
    out = capsys.readouterr().out
    if purge:
        assert "holding folder:" in out and held in out and "1 put away" in out
    else:
        assert held not in out or "still in" in out


# --- R1: the keys of the one delete ---------------------------------------------


def test_drop_state_deletes_only_mindflocks_own_state_files(env, tmp_path):
    from backend.web.core import removals

    mine = os.path.join(str(env["tmp"]), "w1", "notes.json")
    write(mine, "{}\n")
    assert removals.drop_state(mine, "a test")
    assert os.path.isfile(mine)
    os.makedirs(holding.root(), exist_ok=True)
    own = os.path.join(holding.root(), holding.KEPT_PINS)
    write(own, "{}\n")
    folder = os.path.join(holding.root(), "not-a-file")
    os.makedirs(folder)
    assert removals.drop_state(folder, "a test") and os.path.isdir(folder)
    assert removals.drop_state(own, "a test") == "" and not os.path.exists(own)


def test_a_private_temp_folder_made_public_is_moved_not_deleted(env):
    from backend.web.core import removals

    d, proof = removals.mkdtemp(prefix="mf-r10-", dir=str(env["tmp"]))
    write(os.path.join(d, "x"), "x\n")
    os.chmod(d, 0o755)  # anyone could have written in it since
    assert removals.remove(d, "a test", proof=proof) == ""
    held = holding.find(d)
    assert held and os.path.isfile(os.path.join(held["folder"], "x"))


def test_a_deleted_share_is_moved_whole_to_the_holding_folder(env, monkeypatch):
    from backend.peer import paths
    from backend.peer import share

    sd = os.path.join(str(env["tmp"]), "peer", "shares")
    monkeypatch.setattr(paths, "shares_dir", lambda: sd)
    sid = "0123456789abcdef"
    write(os.path.join(sd, sid, "work", "made.py"), "what an agent made\n")
    assert share.remove_share(sid) is True
    held = holding.find(os.path.join(sd, sid))
    assert held, "moved, not deleted"
    assert open(os.path.join(held["folder"], "work", "made.py")).read() == (
        "what an agent made\n"
    )


def test_a_proof_holds_for_its_own_name_only_not_a_hard_link(env):
    from backend.web.core import removals

    tmp = os.path.join(str(env["tmp"]), "ours.tmp")
    write(tmp, "ours\n")
    proof = removals.made(tmp)
    other = os.path.join(str(env["tmp"]), "someone-elses-name")
    os.link(tmp, other)
    proof = removals.made(tmp)  # after the link: same inode, same shape
    assert removals.remove(other, "a test", proof=proof) == ""
    assert holding.find(other), "another name of it is moved, not deleted"


def test_a_failed_base_clone_moves_what_was_at_its_path(env, monkeypatch):
    from pathlib import Path

    from backend.session import provisioned as pv

    base = Path(str(env["tmp"])) / "base"
    write(str(base / "mine.txt"), "someone's file at that path\n")
    monkeypatch.setattr(pv, "point_origin_at_forge", lambda *a, **k: None)
    settings = pv.ProvisionSettings(
        repo_url=env["repo"], workspace_dir=Path(str(env["tmp"])) / "ws"
    )
    pv._clone_base_repo(base, settings)
    assert (base / ".git").exists()
    held = holding.find(str(base))
    assert held and open(os.path.join(held["folder"], "mine.txt")).read() == (
        "someone's file at that path\n"
    )


def test_disk_cleanup_reads_a_detached_heads_commit_as_work(env):
    from backend.web.core import disk_ledger
    from backend.web.core import worktree_gc as gc

    path = os.path.join(str(env["tmp"]), "d")
    _clone(env["repo"], path)
    git(path, "checkout", "-q", "--detach")
    commit(path, "x.txt", "made on a detached HEAD\n")
    got = disk_ledger.checkout_work(path)
    assert any(code == gc.B_UNPUSHED and "1 commit" in text for code, text in got), got
