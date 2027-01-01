"""core.work_pin: a folder's uncommitted work is kept exactly (index and
working tree both) before the folder may go, or the folder stays."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

from backend.web.core import work_pin as wp


def git(cwd, *args, check=True, input=None):
    cp = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, input=input, check=False
    )
    if check and cp.returncode != 0:
        raise AssertionError(cp.stderr.decode())
    return cp.stdout.decode().strip()


@pytest.fixture
def wt(tmp_path):
    repo = tmp_path / "acme-api"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a1\n")
    (repo / "gone.txt").write_text("bye\n")
    (repo / "run.sh").write_text("#!/bin/sh\n")
    (repo / ".gitignore").write_text("*.log\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    path = tmp_path / "worktrees" / "nl-work"
    git(repo, "worktree", "add", "-q", "-b", "agent/nl-work", str(path))
    return {"repo": repo, "path": path}


def state(path):
    """Everything that must come back: status, the staged and the on-disk
    bytes and modes of every file."""
    out = {"status": git(path, "status", "--porcelain=v2", "--untracked-files=all")}
    out["index"] = git(path, "ls-files", "-s")
    files = {}
    for dp, dn, fn in os.walk(path):
        dn[:] = [d for d in dn if d != ".git"]
        for f in fn:
            full = os.path.join(dp, f)
            rel = os.path.relpath(full, path)
            if f == ".git":
                continue
            if os.path.islink(full):
                files[rel] = ("link", os.readlink(full))
            else:
                files[rel] = (
                    oct(os.stat(full).st_mode & 0o777),
                    open(full, "rb").read(),
                )
    out["files"] = files
    return out


def round_trip(wt):
    path, repo = wt["path"], wt["repo"]
    head = git(path, "rev-parse", "HEAD")
    before = state(path)
    pin, why = wp.snapshot(str(path), head, "nl-work")
    assert why == "" and pin and not pin.get("clean"), why
    git(repo, "update-ref", "refs/mindflock/tidied/test", pin["work"])
    assert wp.read_back(str(repo), pin)
    git(repo, "worktree", "remove", "--force", str(path))
    assert not path.exists()
    git(repo, "worktree", "add", "-q", "--detach", str(path), head)
    assert wp.lay_back(str(path), pin) == ""
    after = state(path)
    for k in ("index", "files"):
        assert after[k] == before[k], k
    # Status lines carry the branch only in headers we didn't ask for.
    assert after["status"] == before["status"]
    return before


def test_staged_then_edited_keeps_all_three_versions(wt):
    p = wt["path"]
    (p / "a.txt").write_text("a2 staged\n")
    git(p, "add", "a.txt")
    (p / "a.txt").write_text("a3 on disk\n")
    before = round_trip(wt)
    assert git(p, "show", ":a.txt") == "a2 staged"
    assert (p / "a.txt").read_text() == "a3 on disk\n"
    assert before["files"]["a.txt"][1] == b"a3 on disk\n"


def test_untracked_deleted_binary_exec_and_link_come_back(wt):
    p = wt["path"]
    (p / "new" / "deep").mkdir(parents=True)
    (p / "new" / "deep" / "pic.bin").write_bytes(bytes(range(256)) * 4)
    (p / "gone.txt").unlink()
    os.chmod(p / "run.sh", 0o755)
    os.symlink("a.txt", p / "link")
    (p / "debug.log").write_text("ignored, not pinned\n")
    path = wt["path"]
    head = git(path, "rev-parse", "HEAD")
    pin, why = wp.snapshot(str(path), head)
    assert why == "", why
    os.unlink(p / "debug.log")  # ignored files are kept aside elsewhere
    round_trip(wt)
    assert os.access(p / "run.sh", os.X_OK) and os.readlink(p / "link") == "a.txt"
    assert not (p / "gone.txt").exists()


def test_bytes_a_filter_would_change_are_kept_as_they_are(wt):
    p = wt["path"]
    git(p, "config", "core.autocrlf", "input")
    (p / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
    round_trip(wt)
    assert (p / "crlf.txt").read_bytes() == b"one\r\ntwo\r\n"


def test_a_clean_folder_needs_no_pin(wt):
    head = git(wt["path"], "rev-parse", "HEAD")
    pin, why = wp.snapshot(str(wt["path"]), head)
    assert why == "" and pin["clean"]


@pytest.mark.parametrize("case", ["merge", "unmerged", "intent", "submodule"])
def test_what_cant_be_kept_exactly_makes_the_folder_stay(wt, case):
    p, repo = wt["path"], wt["repo"]
    if case == "merge":
        (p / "a.txt").write_text("x\n")
        gd = git(p, "rev-parse", "--absolute-git-dir")
        open(os.path.join(gd, "MERGE_HEAD"), "w").write(
            git(p, "rev-parse", "HEAD") + "\n"
        )
        want = wp.K_BUSY
    elif case == "unmerged":
        head = git(p, "rev-parse", "HEAD")
        blob = git(p, "hash-object", "-w", "a.txt")
        git(
            p,
            "update-index",
            "--index-info",
            input=(
                "0 %s\ta.txt\n100644 %s 1\ta.txt\n100644 %s 2\ta.txt\n"
                % ("0" * 40, blob, blob)
            ).encode(),
        )
        want = wp.K_UNMERGED
        assert head
    elif case == "intent":
        (p / "later.txt").write_text("later\n")
        git(p, "add", "-N", "later.txt")
        want = wp.K_INTENT
    else:
        (p / ".gitmodules").write_text(
            '[submodule "lib"]\n\tpath = lib\n\turl = ../lib\n'
        )
        want = wp.K_SUBMODULE
    pin, why = wp.snapshot(str(p), git(p, "rev-parse", "HEAD"))
    assert pin is None and why == want


def test_the_real_index_is_never_written_by_a_snapshot(wt):
    p = wt["path"]
    (p / "a.txt").write_text("changed\n")
    (p / "new.txt").write_text("new\n")
    gd = git(p, "rev-parse", "--absolute-git-dir")
    idx = os.path.join(gd, "index")
    before = open(idx, "rb").read(), os.stat(idx).st_mtime_ns
    pin, why = wp.snapshot(str(p), git(p, "rev-parse", "HEAD"))
    assert why == ""
    assert (open(idx, "rb").read(), os.stat(idx).st_mtime_ns) == before
    assert "?? new.txt" in git(p, "status", "--porcelain")


def test_a_file_changed_after_the_pin_fails_verification(wt):
    p = wt["path"]
    (p / "a.txt").write_text("pinned\n")
    head = git(p, "rev-parse", "HEAD")
    pin, why = wp.snapshot(str(p), head)
    assert why == ""
    (p / "a.txt").write_text("changed after\n")
    assert wp.verify(str(p), head, pin["index_tree"], pin["work_tree"]) != ""
    (p / "late.txt").write_text("new after\n")
    (p / "a.txt").write_text("pinned\n")
    assert wp.verify(str(p), head, pin["index_tree"], pin["work_tree"]) != ""


def test_lay_back_never_writes_through_a_link(wt, tmp_path):
    p, repo = wt["path"], wt["repo"]
    (p / "sub").mkdir()
    (p / "sub" / "f.txt").write_text("in sub\n")
    head = git(p, "rev-parse", "HEAD")
    pin, why = wp.snapshot(str(p), head)
    assert why == ""
    git(repo, "update-ref", "refs/mindflock/tidied/t2", pin["work"])
    git(repo, "worktree", "remove", "--force", str(p))
    git(repo, "worktree", "add", "-q", "--detach", str(p), head)
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, p / "sub")
    assert wp.lay_back(str(p), pin) != ""
    assert not (outside / "f.txt").exists()
