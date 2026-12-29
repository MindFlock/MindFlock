"""What a bundle's re-created history keeps of each commit (core.session_bundle).

core.come_home matches the commits that come back to the ones that left by
exactly these: the same tree (an executable bit included), the same author
and committer lines (names, emails, dates and time zones), and the same
message bar trailing newlines. Pinned here so a change to the export that
would break a return into the session's own folder is seen where it is
made.
"""

from __future__ import annotations

import os
import subprocess

from backend.web.core import come_home as CH
from backend.web.core import session_bundle as SB


def git(cwd, *args, env=None):
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env=dict(os.environ, **(env or {})),
    ).stdout.strip()


def gd(folder):
    """The git dir of ``folder`` (come_home reads commits by it)."""
    return git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir")


def test_the_export_keeps_what_a_return_is_matched_by(tmp_path):
    repo = str(tmp_path / "repo")
    os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    with open(os.path.join(repo, "run.sh"), "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(os.path.join(repo, "run.sh"), 0o755)
    git(repo, "add", "-A")
    who = ["-c", "user.name=Some One", "-c", "user.email=one@example.invalid"]
    git(repo, *who, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "sess/b")
    with open(os.path.join(repo, "a.txt"), "w") as f:
        f.write("a\n")
    git(repo, "add", "a.txt")
    git(
        repo,
        *who,
        "commit",
        "-q",
        "-m",
        "Subject\n\nBody line.",
        env={
            "GIT_AUTHOR_DATE": "1767000000 -0500",
            "GIT_COMMITTER_DATE": "1767000500 +0930",
        },
    )
    fork = git(repo, "merge-base", "main", "HEAD")
    out = str(tmp_path / "out")
    os.makedirs(out)
    exp = SB.export(repo, "sess/b", fork, out)
    dest = str(tmp_path / "there")
    got = SB.unpack(exp["path"], dest, "sess/b")

    here = CH._commit(git(repo, "rev-parse", "HEAD"), gd(repo))
    came = CH._commit(got["head"], gd(dest))
    assert came["headers"] != here["headers"]  # new hash: another parent
    assert CH._same_commit(here, came)
    # The snapshot below it has the fork point's tree (an exec bit kept).
    snap = CH._commit(git(dest, "rev-parse", "HEAD^"), gd(dest))
    assert CH._field(snap, b"tree") == CH._field(CH._commit(fork, gd(repo)), b"tree")
    assert git(dest, "ls-tree", "HEAD", "run.sh").startswith("100755")
    # Written again here with only its parent changed, the message is the
    # original's exactly (the export's extra trailing newline taken off).
    raw = CH._reparent(came, fork)
    assert raw.split(b"\n\n", 1)[1] == here["raw"].split(b"\n\n", 1)[1]
    assert exp["merges"] == 0


def test_the_export_counts_the_merges_it_flattens(tmp_path):
    """A merge travels as one plain commit; the export says how many, so a
    return can fall back instead of losing the merged commits' own record."""
    repo = str(tmp_path / "repo")
    os.makedirs(repo)
    who = ["-c", "user.name=Some One", "-c", "user.email=one@example.invalid"]
    git(repo, "init", "-q", "-b", "main")
    git(repo, *who, "commit", "-q", "--allow-empty", "-m", "base")
    git(repo, "checkout", "-q", "-b", "side")
    git(repo, *who, "commit", "-q", "--allow-empty", "-m", "side work")
    git(repo, "checkout", "-q", "-b", "sess/b", "main")
    git(repo, *who, "commit", "-q", "--allow-empty", "-m", "own work")
    git(repo, *who, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    out = str(tmp_path / "out")
    os.makedirs(out)
    exp = SB.export(repo, "sess/b", "", out)
    assert exp["merges"] == 1
    got = SB.unpack(exp["path"], str(tmp_path / "there"), "sess/b")
    # What travelled: one straight line, the merge as one plain commit.
    line = git(str(tmp_path / "there"), "log", "--format=%s|%p", got["head"])
    assert "side work" not in line and len(line.splitlines()) == 3
