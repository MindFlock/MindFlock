"""The ``leftovers-*`` preview scenarios (core.holding): Left over as a new
person first sees it, with nothing in it, one folder, and 30.

Each folder is a real checkout of a scratch repository, put away by
``holding.put`` in a child process on the scratch home's environment, as a
closed session's cleanup puts one away: the server reads them from disk.
Open with ``--view '#todo' --click '#todo-leftovers'``.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_PUT = r"""
import json, sys
from backend.web.core import holding
for job in json.loads(sys.argv[1]):
    rec, err = holding.put(job["path"], job["why"], repo=job["repo"],
                           title=job["title"], kind=job["kind"])
    if err:
        print("put refused %s: %s" % (job["path"], err), file=sys.stderr)
"""

_TOPICS = [
    "auth-fix",
    "billing-retry",
    "csv-export",
    "docs-typos",
    "email-digest",
    "feature-flags",
    "graphql-errors",
    "health-check",
    "i18n-dates",
    "job-queue",
    "api-keys",
    "rate-limits",
    "metrics-panel",
    "notify-slack",
    "oauth-google",
    "pager-rotation",
    "queue-backoff",
    "retry-webhooks",
    "search-index",
    "token-refresh",
    "upload-resume",
    "audit-log",
    "dark-mode",
    "signup-copy",
    "cache-warmup",
    "pdf-invoices",
    "sso-okta",
    "cli-help",
    "logo-svg",
    "onboarding-tour",
]


def _git(cwd, *args) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(cwd),
            "-c",
            "user.name=preview",
            "-c",
            "user.email=preview@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def _held(n):
    def make(sb, made, repos, log) -> None:
        if not n:
            return
        repo = sb.home / "work" / "acme-api"
        if not (repo / ".git").exists():
            repo.mkdir(parents=True, exist_ok=True)
            _git(repo, "init", "-q", "-b", "main")
            (repo / "README.md").write_text("acme-api\n", encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-q", "-m", "init")
        wt_root = sb.mf_home / "worktrees" / "preview"
        wt_root.mkdir(parents=True, exist_ok=True)
        jobs = []
        for i in range(n):
            title = _TOPICS[i % len(_TOPICS)]
            folder = wt_root / ("%s_%012x" % (title, 0x18F5D6AE8BDA + i))
            branch = "preview/" + title
            _git(repo, "worktree", "add", "-q", "-b", branch, str(folder), "main")
            # What a session leaves: a commit of its own, some build output
            # (ignored) and, in every third one, an edit never committed.
            (folder / ("%s.md" % title)).write_text("notes\n", encoding="utf-8")
            _git(folder, "add", ".")
            _git(folder, "commit", "-q", "-m", "work on " + title)
            build = folder / "node_modules" / "pkg"
            build.mkdir(parents=True, exist_ok=True)
            (build / "index.js").write_bytes(b"x" * (40_000 * (1 + i % 7)))
            (folder / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
            if i % 3 == 0:
                (folder / "README.md").write_text(
                    "acme-api, edited\n", encoding="utf-8"
                )
            jobs.append(
                {
                    "path": str(folder),
                    "repo": str(repo),
                    "title": title,
                    "why": "its session was closed",
                    # As real callers put folders away: a closed session's
                    # tidy, a Remove pressed here, a deleted session.
                    "kind": ("auto", "removed", "deleted")[i % 3],
                }
            )
        env = dict(sb.env or sb.build_env())
        env["PYTHONPATH"] = str(ROOT)
        cp = subprocess.run(
            [sys.executable, "-c", _PUT, json.dumps(jobs)],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
        )
        if cp.returncode or cp.stderr.strip():
            log.append(
                "putting folders away: %s" % (cp.stderr.strip() or cp.returncode)
            )

    return make


def register(scenarios) -> None:
    for name, n, words in (
        ("leftovers-empty", 0, "Left over with nothing in it (its first-run state)."),
        ("leftovers-one", 1, "Left over with one folder a closed session left."),
        (
            "leftovers-30",
            30,
            "Left over with 30 folders closed sessions left (every third with "
            "an edit never committed).",
        ),
    ):
        scenarios.SCENARIOS[name] = {
            "summary": words + " Open with --view '#todo' --click '#todo-leftovers'.",
            "sessions": [],
            "routes": [],
            "todos": False,
            "worker_report": False,
            "after": [_held(n)],
        }
