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

    here = CH._commit(repo, git(repo, "rev-parse", "HEAD"))
    came = CH._commit(dest, got["head"])
    assert came["headers"] != here["headers"]  # new hash: another parent
    assert CH._same_commit(here, came)
    # The snapshot below it has the fork point's tree (an exec bit kept).
    snap = CH._commit(dest, git(dest, "rev-parse", "HEAD^"))
    assert CH._field(snap, b"tree") == CH._field(CH._commit(repo, fork), b"tree")
    assert git(dest, "ls-tree", "HEAD", "run.sh").startswith("100755")
    # Written again here with only its parent changed, the message is the
    # original's exactly (the export's extra trailing newline taken off).
    raw = CH._reparent(came, fork)
    assert raw.split(b"\n\n", 1)[1] == here["raw"].split(b"\n\n", 1)[1]
