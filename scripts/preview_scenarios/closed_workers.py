"""The ``closed-workers`` preview scenario (core.finished_tidy).

What a busy evening leaves in Recently closed: 40 finished workers of one
lead (``api-lead``, closed too), 30 of them with their folders tidied away
(everything in git; Reopen puts the folder back) and 10 closed within the
last minutes, plus three sessions the person closed. Written straight into
the scratch home's Recently closed store; one scratch repository holds the
branches, so every row can reopen.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import time


def _git(cwd, *args) -> None:
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def _store(sb, made, repos, log) -> None:
    repo = sb.home / "work" / "acme-api"
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        _git(repo, "init", "-q", "-b", "main")
        (repo / "README.md").write_text("acme-api\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(
            repo,
            "-c",
            "user.name=preview",
            "-c",
            "user.email=preview@example.com",
            "commit",
            "-q",
            "-m",
            "init",
        )
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    wt_root = sb.mf_home / "worktrees" / "preview"
    now = time.time()
    entries = []

    def entry(title, ago_min, parent="", spawned=False, tidied=False):
        branch = "preview/" + title
        _git(repo, "branch", "-f", branch, "main")
        folder = wt_root / ("%s_%012x" % (title, abs(hash(title)) % (16**12)))
        at = dt.datetime.fromtimestamp(now - ago_min * 60).astimezone().isoformat()
        e = {
            "id": "%s-%d" % (title, int(now)),
            "title": title,
            "branch": branch,
            "folder": str(folder),
            "closed_at": at,
            "data": {
                "title": title,
                "program": "claude",
                "spawned": spawned,
                "parent": parent,
                "worktree": {
                    "repo_path": str(repo),
                    "worktree_path": str(folder),
                    "branch_name": branch,
                },
            },
        }
        if tidied:
            e["tidied"] = {
                "at": now,
                "head": head,
                "branch": branch,
                "repo": str(repo),
                "kept": "",
                "ref": "",
                "state": "gone",
            }
        else:
            folder.mkdir(parents=True, exist_ok=True)
        entries.append(e)

    topics = [
        "auth",
        "billing",
        "csv",
        "docs",
        "email",
        "flags",
        "graphql",
        "health",
        "i18n",
        "jobs",
        "keys",
        "limits",
        "metrics",
        "notify",
        "oauth",
        "pager",
        "queue",
        "retry",
        "search",
        "tokens",
    ]
    for i in range(40):
        name = "%s-%s" % (topics[i % 20], "fix" if i < 20 else "test")
        entry(name, 25 + i * 9, parent="api-lead", spawned=True, tidied=i >= 10)
    entry("api-lead", 20)
    entry("landing-copy", 90 * 24 * 60 // 60, tidied=True)
    entry("pricing-page", 300)
    entry("release-notes", 60 * 30, tidied=True)
    path = sb.mf_home / "recently_closed.json"
    path.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def register(scenarios) -> None:
    scenarios.SCENARIOS["closed-workers"] = {
        "summary": "Recently closed after a busy evening: 40 finished workers "
        "of api-lead (30 with their folders tidied away, in git), the lead, "
        "and three sessions of your own.",
        "sessions": [],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "after": [_store],
    }
