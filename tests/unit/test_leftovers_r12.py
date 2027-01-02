"""The owner's ruling after judge 12, on real repositories and real
renames. None of these touch the owner's Trash: each test has a Trash
folder of its own (``MINDFLOCK_TRASH_DIR`` from tests/conftest.py, or a
scratch ``HOME`` / ``XDG_DATA_HOME`` and a stand-in for ``osascript``).

* T1 — MindFlock never destroys a person's folder: "Empty" is Move to
  Trash, one rename into the system's Trash (macOS, freedesktop,
  Windows); no Trash on the folder's volume and it is not offered.
* T2 — Drop never trusts a remote-tracking ref, and deletes the ref only.
* T3 — Put refuses a clone whose linked worktrees live outside it.
* T4 — Rewind and the PR refresh keep ignored files in the way too.
* T5 — nothing of a folder in the Trash stays in MindFlock's home.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest

from backend.web.core import holding
from backend.web.core import os_trash

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401


def _worktree(env, name):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", "u/" + name, path)
    return path


def _plain(env, name, text="mine\n"):
    p = os.path.join(str(env["tmp"]), name)
    write(os.path.join(p, "f.txt"), text)
    return p


# --- T1: the freedesktop Trash -----------------------------------------------


def test_the_trash_note_says_where_it_came_from_and_when(env):
    p = _plain(env, "notes")
    rec, _ = holding.put(p, "t", kind="put_away")
    assert holding.empty(rec["id"]) == (rec["bytes"], "")
    trash = os.environ["MINDFLOCK_TRASH_DIR"]
    assert os.listdir(os.path.join(trash, "files")) == ["notes"]
    note = open(os.path.join(trash, "info", "notes.trashinfo")).read().splitlines()
    assert note[0] == "[Trash Info]"
    assert note[1] == "Path=" + rec["folder"].replace(" ", "%20")
    stamp = note[2].split("=", 1)[1]
    assert note[2].startswith("DeletionDate=") and time.strptime(
        stamp, "%Y-%m-%dT%H:%M:%S"
    )


def test_a_name_the_trash_has_already_gets_its_own(env):
    for _ in range(2):
        p = _plain(env, "same name")
        rec, _ = holding.put(p, "t", kind="put_away")
        assert holding.empty(rec["id"])[1] == ""
    trash = os.environ["MINDFLOCK_TRASH_DIR"]
    assert sorted(os.listdir(os.path.join(trash, "files"))) == [
        "same name",
        "same name.2",
    ]
    assert sorted(os.listdir(os.path.join(trash, "info"))) == [
        "same name.2.trashinfo",
        "same name.trashinfo",
    ]
    assert "Path=" in open(os.path.join(trash, "info", "same name.2.trashinfo")).read()


def test_a_name_another_program_left_in_the_trash_is_never_written_over(env):
    """A ``files/<name>`` with no note (another program's): the rename
    never lands on it (an empty folder there would be replaced)."""
    trash = os.environ["MINDFLOCK_TRASH_DIR"]
    os.makedirs(os.path.join(trash, "files", "taken"))
    os.makedirs(os.path.join(trash, "info"))
    p = _plain(env, "taken")
    rec, _ = holding.put(p, "t", kind="put_away")
    assert holding.empty(rec["id"])[1] == ""
    assert os.listdir(os.path.join(trash, "files", "taken")) == []
    assert open(os.path.join(trash, "files", "taken.2", "f.txt")).read() == "mine\n"


def test_a_volume_trash_names_its_path_from_the_volume_top(env, monkeypatch):
    """freedesktop: in a volume's own Trash (``$top/.Trash-<uid>``) the
    note's Path is relative to the volume's top folder."""
    top = str(env["tmp"])
    os.makedirs(os.path.join(top, "data", "Trash"))
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    monkeypatch.setenv("XDG_DATA_HOME", os.path.join(top, "data"))
    monkeypatch.setattr(os_trash, "_kind", lambda: "freedesktop")
    monkeypatch.setattr(os_trash, "_mount", lambda p: top)
    real = os_trash._same_disk
    monkeypatch.setattr(
        os_trash,
        "_same_disk",
        lambda t, p: False if "data" in t else real(t, p),  # home Trash: elsewhere
    )
    p = _plain(env, "on-a-volume")
    want = os.path.join(top, ".Trash-%d" % os.getuid())
    assert os_trash.where(p) == (want, "")
    monkeypatch.setattr(os_trash, "_same_disk", real)
    dest, err = os_trash._move_fd(p, want, False)
    assert err == "" and dest == os.path.join(want, "files", "on-a-volume")
    note = open(os.path.join(want, "info", "on-a-volume.trashinfo")).read()
    assert "\nPath=on-a-volume\n" in note


def test_the_home_trash_is_made_on_first_use_with_an_absolute_path(env, monkeypatch):
    data = os.path.join(str(env["tmp"]), "data")
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    monkeypatch.setenv("XDG_DATA_HOME", data)
    monkeypatch.setattr(os_trash, "_kind", lambda: "freedesktop")
    p = _plain(env, "home trash")
    assert os_trash.where(p) == (os.path.join(data, "Trash"), "")
    dest, err = os_trash.move(p, "a test")
    assert err == "" and dest == os.path.join(data, "Trash", "files", "home trash")
    note = open(os.path.join(data, "Trash", "info", "home trash.trashinfo")).read()
    assert "\nPath=%s\n" % p.replace(" ", "%20") in note


def test_a_test_run_never_reaches_the_real_trash(monkeypatch, tmp_path):
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    p = tmp_path / "x"
    p.mkdir()
    assert os_trash.where(str(p)) == ("", os_trash.K_TEST)
    assert os_trash.move(str(p), "a test") == ("", os_trash.K_TEST)
    assert p.is_dir()


# --- T1: macOS ----------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS Trash")
def test_macos_moves_through_the_system_call_into_the_homes_trash(env, monkeypatch):
    """The macOS path end to end but for NSFileManager itself: a scratch
    HOME with its own ``.Trash``, and a stand-in ``osascript`` that does
    what trashItemAtURL does on one volume (one rename) and answers the
    same way. The owner's ~/.Trash is never named."""
    home = os.path.join(str(env["tmp"]), "home-of-the-test")
    os.makedirs(os.path.join(home, ".Trash"))
    fake = os.path.join(str(env["tmp"]), "osascript")
    with open(fake, "w") as f:
        f.write(
            "#!/bin/sh\n"
            'eval "last=\\${$#}"\n'
            'dest="%s/.Trash/$(basename "$last")"\n'
            'mv "$last" "$dest" && echo "OK $dest"\n' % home
        )
    os.chmod(fake, 0o755)
    monkeypatch.setattr(os_trash, "OSASCRIPT", fake)
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    p = _plain(env, "mac folder")
    rec, _ = holding.put(p, "t", kind="put_away")
    assert holding.empty(rec["id"])[1] == ""
    assert open(os.path.join(home, ".Trash", "mac folder", "f.txt")).read() == "mine\n"
    assert not os.path.exists(rec["folder"])


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS Trash")
def test_macos_refuses_when_the_system_call_says_no(env, monkeypatch):
    home = os.path.join(str(env["tmp"]), "home-of-the-test")
    os.makedirs(os.path.join(home, ".Trash"))
    fake = os.path.join(str(env["tmp"]), "osascript")
    with open(fake, "w") as f:
        f.write("#!/bin/sh\necho 'ERR The operation couldn’t be completed.'\n")
    os.chmod(fake, 0o755)
    monkeypatch.setattr(os_trash, "OSASCRIPT", fake)
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    p = _plain(env, "stays")
    rec, _ = holding.put(p, "t", kind="put_away")
    n, why = holding.empty(rec["id"])
    assert n == 0 and "couldn’t be completed" in why and rec["folder"] in why
    assert os.path.isdir(rec["folder"])
    assert [i["id"] for i in holding.summary()["items"]] == [rec["id"]]


@pytest.mark.skipif(sys.platform != "darwin", reason="the macOS Trash")
def test_macos_with_no_trash_on_the_volume_is_not_offered(env, monkeypatch):
    home = os.path.join(str(env["tmp"]), "a-home-without-a-trash")
    os.makedirs(home)
    monkeypatch.setenv("HOME", home)
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    trash, why = os_trash.where(_plain(env, "x"))
    assert trash == "" and why == os_trash.K_NO_TRASH % os.path.join(home, ".Trash")


# --- T1: another disk ----------------------------------------------------------


def test_no_trash_on_the_folders_disk_is_not_offered_and_says_where(env, monkeypatch):
    p = _plain(env, "far")
    rec, _ = holding.put(p, "t", kind="put_away")
    monkeypatch.setattr(os_trash, "_same_disk", lambda t, path: False)
    row = holding.summary()["items"][0]
    assert row["trash"] is False
    assert "another disk" in row["trash_words"] and rec["folder"] in row["trash_words"]
    assert "remove it yourself" in row["trash_words"]
    n, why = holding.empty(rec["id"])
    assert n == 0 and "another disk" in why and rec["folder"] in why
    assert open(os.path.join(rec["folder"], "f.txt")).read() == "mine\n"
    assert not os.path.exists(os.environ["MINDFLOCK_TRASH_DIR"])


def test_a_rename_that_fails_leaves_no_note_and_the_row(env, monkeypatch):
    p = _plain(env, "kept")
    rec, _ = holding.put(p, "t", kind="put_away")
    real = os.rename

    def fails(a, b):
        if "files" in b:
            raise OSError(18, "Cross-device link")
        return real(a, b)

    monkeypatch.setattr(os, "rename", fails)
    n, why = holding.empty(rec["id"])
    assert n == 0 and "Cross-device link" in why
    monkeypatch.setattr(os, "rename", real)
    assert os.listdir(os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "info")) == []
    assert holding.read(rec["id"])["state"] == "held"
    assert [i["id"] for i in holding.summary()["items"]] == [rec["id"]]


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows Recycle Bin")
def test_windows_refuses_a_network_share(monkeypatch):
    monkeypatch.delenv("MINDFLOCK_TRASH_DIR")
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    # The person's own home, played by a scratch one with a stand-in for the
    # system call (judge 19, B3: a real scratch home is refused).
    monkeypatch.setattr(os_trash, "scratch_home", lambda: "")
    assert os_trash._where_windows(r"\\server\share\x")[0] == ""


# --- T1: a stop half way -------------------------------------------------------


def test_a_move_to_the_trash_stopped_half_way_is_finished_by_the_list(env):
    w = _worktree(env, "w-half")
    git(w, "checkout", "-q", "--detach")
    loose = commit(w, "l.txt", "on no branch\n")
    rec, _ = holding.put(w, "t", repo=env["repo"], kind="put_away")
    rec_dir = os.path.dirname(rec["folder"])
    holding._write(rec_dir, dict(holding.read(rec["id"]), state="trashing"))
    # Still here: simply held.
    assert [i["id"] for i in holding.summary()["items"]] == [rec["id"]]
    # The rename happened, then the stop: the list finishes what was left.
    os.rename(rec["folder"], os.path.join(str(env["tmp"]), "in-a-trash"))
    s = holding.summary()
    assert s["items"] == []
    # It went to a Trash MindFlock doesn't know: never dropped (unsure), its
    # record "trashed" with no trash_path, and no row (the owner's rule,
    # 2027-01-02: Left over lists only folders that exist).
    assert s["lost"] == [] and [r["id"] for r in holding.lost()] == [rec["id"]]
    assert holding.read(rec["id"])["state"] == "trashed"
    assert {p["ref"]: p["sha"] for p in holding.kept_pins()} == {rec["pin"]: loose}


# --- T2 -------------------------------------------------------------------------


def test_drop_counts_a_commit_only_a_stale_remote_ref_has(env):
    """Judge 12, fault 5: a kept pin whose commit only a remote-tracking
    ref has besides is "the only one"; the row says a Drop lets git delete
    it, and the Drop deletes the ref only."""
    repo = env["repo"]
    srv = os.path.join(str(env["tmp"]), "server.git")
    subprocess.run(["git", "init", "-q", "--bare", srv], check=True)
    git(repo, "remote", "add", "origin", srv)
    w = _worktree(env, "w-gone")
    c = commit(w, "work.txt", "pushed once\n")
    git(w, "push", "-q", "origin", "u/w-gone")
    rec, _ = holding.put(w, "t", repo=repo)
    git(repo, "branch", "-D", "u/w-gone")
    assert holding.empty(rec["id"])[1] == ""
    row = next(p for p in holding.kept_pins() if p["sha"] == c)
    assert row["only"] == 1, row
    assert "git deletes it at its own next clean-up" in row["words"]
    assert holding.drop_kept_pin(row["ref"], seen=0).startswith("1 commit")
    assert holding.drop_kept_pin(row["ref"], seen=1) == ""
    assert git(repo, "cat-file", "-t", c) == "commit"


def test_drop_trusts_a_local_branch_and_another_kept_pin(env):
    repo = env["repo"]
    w = _worktree(env, "w-both")
    git(w, "checkout", "-q", "--detach")
    c = commit(w, "x.txt", "x\n")
    rec, _ = holding.put(w, "t", repo=repo)
    assert holding.empty(rec["id"])[1] == ""
    git(repo, "update-ref", "refs/mindflock/kept/other-1", c)
    row = next(p for p in holding.kept_pins() if p["sha"] == c)
    assert row["only"] == 0 and "a Drop deletes only this pin" in row["words"]


# --- T3 -------------------------------------------------------------------------


def test_put_refuses_a_clone_whose_worktree_lives_outside_it_and_names_it(env):
    clone = os.path.join(str(env["tmp"]), "ws", "clone")
    os.makedirs(os.path.dirname(clone))
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    alt = os.path.join(str(env["tmp"]), "elsewhere", "alt")
    git(clone, "worktree", "add", "-q", "-b", "alt", alt)
    rec, why = holding.put(clone, "t", kind="deleted")
    assert rec is None and alt in why and "git worktree remove" in why
    assert os.path.isdir(os.path.join(clone, ".git")) and git(alt, "status") != ""
    assert not os.listdir(holding.root()) or os.listdir(holding.root()) == [".lock"]


def test_put_takes_a_clone_whose_outside_worktree_is_gone_or_inside(env):
    clone = os.path.join(str(env["tmp"]), "ws", "clone2")
    os.makedirs(os.path.dirname(clone))
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    gone = os.path.join(str(env["tmp"]), "gone")
    git(clone, "worktree", "add", "-q", "-b", "gone", gone)
    os.rename(gone, gone + "-deleted-by-hand")
    subprocess.run(["rm", "-rf", gone + "-deleted-by-hand"], check=True)
    git(clone, "worktree", "add", "-q", "-b", "inner", os.path.join(clone, "inner"))
    rec, why = holding.put(clone, "t", kind="deleted")
    assert rec and why == ""


def test_put_refuses_a_bare_repository_nested_in_the_folder_too(env):
    top = os.path.join(str(env["tmp"]), "proj")
    bare = os.path.join(top, "mirror.git")
    os.makedirs(top)
    subprocess.run(["git", "clone", "-q", "--bare", env["repo"], bare], check=True)
    out = os.path.join(str(env["tmp"]), "out")
    subprocess.run(
        ["git", "--git-dir", bare, "worktree", "add", "-q", out, "main"], check=True
    )
    rec, why = holding.put(top, "t", kind="put_away")
    assert rec is None and out in why


# --- T4 -------------------------------------------------------------------------


def test_in_the_way_finds_only_ignored_files_a_target_would_write_over(env):
    w = _worktree(env, "w-way")
    write(os.path.join(w, ".gitignore"), ".env\nbuild/\nnode_modules/\n")
    git(w, "add", ".gitignore")
    git(w, "commit", "-qm", "ignore")
    target = git(w, "rev-parse", "HEAD")
    # The target tracks .env and build/out.txt (force-added there).
    write(os.path.join(w, ".env"), "TEMPLATE=\n")
    write(os.path.join(w, "build", "out.txt"), "tracked at the target\n")
    git(w, "add", "-f", ".env", "build/out.txt")
    git(w, "commit", "-qm", "templates")
    target = git(w, "rev-parse", "HEAD")
    git(w, "reset", "-q", "--hard", "HEAD~1")
    write(os.path.join(w, ".env"), "SECRET=mine\n")
    write(os.path.join(w, "build", "out.txt"), "my build\n")
    write(os.path.join(w, "build", "other.txt"), "not in the way\n")
    write(os.path.join(w, "node_modules", "x", "i.js"), "not in the way\n")
    assert holding.in_the_way(w, [target]) == [".env", "build/out.txt"]
    assert holding.needs_keep(w, "", "", [target]) is True
    assert holding.in_the_way(w, ["not-a-ref"]) == []


def test_keep_worktree_keeps_ignored_files_in_the_way_and_no_other(env):
    w = _worktree(env, "w-keep")
    write(os.path.join(w, ".gitignore"), ".env\nnode_modules/\n")
    git(w, "add", ".gitignore")
    git(w, "commit", "-qm", "ignore")
    write(os.path.join(w, ".env"), "T=\n")
    git(w, "add", "-f", ".env")
    git(w, "commit", "-qm", "template")
    target = git(w, "rev-parse", "HEAD")
    git(w, "reset", "-q", "--hard", "HEAD~1")
    write(os.path.join(w, ".env"), "T=the-real-one\n")
    write(os.path.join(w, "node_modules", "big.js"), "x\n")
    ref, why = holding.keep_worktree(w, "rewind", "w-keep", [target])
    assert why == ""
    sha = git(w, "rev-parse", ref)
    assert git(w, "show", sha + ":.env") == "T=the-real-one"
    assert "node_modules" not in git(w, "ls-tree", "-r", "--name-only", sha)
    assert git(w, "status", "--porcelain", "--ignored") == "!! .env\n!! node_modules/"


def test_a_resumed_clone_on_another_branch_is_kept_first(env, monkeypatch):
    """A clone-strategy session resumed while its checkout is on another
    branch: Setup checks out its own, which tracks a ``.env`` the other
    branch ignores and the person filled in. It is kept first."""
    from backend.session import provisioned as pv

    clone = os.path.join(str(env["tmp"]), "resume")
    subprocess.run(["git", "clone", "-q", env["repo"], clone], check=True)
    write(os.path.join(clone, ".gitignore"), ".env\n")
    git(clone, "add", ".gitignore")
    git(clone, "commit", "-qm", "ignore")
    git(clone, "branch", "other")
    git(clone, "checkout", "-q", "-b", "u/s1")
    write(os.path.join(clone, ".env"), "SECRET=\n")
    git(clone, "add", "-f", ".env")
    git(clone, "commit", "-qm", "a template")
    git(clone, "checkout", "-q", "other")
    write(os.path.join(clone, ".env"), "SECRET=the-persons\n")
    w = pv.ProvisionedCloneWorktree.__new__(pv.ProvisionedCloneWorktree)
    w.worktreePath, w.branchName, w.sessionName = clone, "u/s1", "s1"
    w._provision_settings = None
    w.baseCommitSHA = "x"
    monkeypatch.setattr(w, "_no_tree_hooks", lambda d: (), raising=False)
    tip = git(clone, "rev-parse", "u/s1")
    w.Setup()
    assert git(clone, "symbolic-ref", "HEAD") == "refs/heads/u/s1"
    kept = [
        p
        for p in holding.kept_pins()
        if "resume-" in p["ref"] and "-tip-" not in p["ref"]
    ]
    assert len(kept) == 1 and kept[0]["title"] == "s1"
    assert git(clone, "show", kept[0]["sha"] + ":.env") == "SECRET=the-persons"
    # Judge 13: its branch's tip was pinned before anything ran.
    tips = [p for p in holding.kept_pins() if "resume-tip-" in p["ref"]]
    assert [p["sha"] for p in tips] == [tip] and tips[0]["from"] == "resume-tip"
    # On its own branch already: nothing is kept again.
    w.Setup()
    assert len([p for p in holding.kept_pins() if "resume-" in p["ref"]]) == 2


# --- T5 -------------------------------------------------------------------------


def test_nothing_of_a_trashed_clone_stays_in_mindflocks_home(env):
    origin = os.path.join(str(env["tmp"]), "origin")
    subprocess.run(["git", "clone", "-q", env["repo"], origin], check=True)
    clone = os.path.join(str(env["home"]), "workspaces", "t-1")
    subprocess.run(["git", "clone", "-q", "file://" + origin, clone], check=True)
    commit(clone, "agent.txt", "the agent's work\n")
    rec, _ = holding.put(clone, "t", kind="deleted")
    assert holding.empty(rec["id"])[1] == ""
    hroot = holding.root()
    assert not os.path.exists(os.path.join(hroot, holding.KEPT_REPO))
    assert holding.kept_pins() == []  # a clone has no pins: nothing listed
    trashed = holding._read_file(
        os.path.join(os.path.dirname(rec["folder"]), "held.json")
    )
    os.rename(trashed["trash_path"], os.path.join(str(env["tmp"]), "emptied"))
    # The Trash was emptied: the next look forgets it by itself (the owner's
    # rule, 2027-01-02, over judge 14's row until Forget it); nothing stays.
    assert holding.summary()["lost"] == []
    assert sorted(os.listdir(hroot)) == [".lock"]
