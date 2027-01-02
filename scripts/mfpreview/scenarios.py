"""Named sample-data sets for the preview, seeded through the server's own
HTTP API (``POST /api/instances``, ``/api/flights/plans``,
``/api/flights/start``, ``/api/todo/items``, a worker's result message) so
what the UI shows is what the real code paths produce — not hand-made JSON.

Only the git repositories are made directly (with the scratch git config):
two small projects, ``acme-api`` and ``acme-web``, with a few commits and a
feature branch. Each session's stub agent plays the role written for it in
``roles.json`` (:mod:`mfpreview.stub_agent`).

A scenario = a list of session names (from :data:`SESSIONS`) + a list of
route names (from :data:`ROUTES`) + extras. :func:`seed` returns a summary
of what it made, including anything that did not reach its intended state —
a scenario never fails the preview for one stubborn row.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from mfpreview.sandbox import PreviewError, Sandbox, call

# --------------------------------------------------------------------------- #
# Repositories
# --------------------------------------------------------------------------- #
REPOS: Dict[str, List[tuple]] = {
    "acme-api": [
        (
            "Initial API skeleton",
            {
                "README.md": "# acme-api\n\nThe Acme accounts and billing API.\n",
                "app/__init__.py": "",
                "app/auth.py": "def login(user, password):\n    return user.check(password)\n",
                "tests/test_auth.py": "def test_login():\n    assert True\n",
            },
        ),
        (
            "Add invoices",
            {"app/billing.py": "def invoices(account):\n    return account.invoices\n"},
        ),
        (
            "Search endpoint",
            {"app/search.py": "def search(q):\n    return []\n"},
        ),
    ],
    "acme-web": [
        (
            "Initial web app",
            {
                "README.md": "# acme-web\n\nThe Acme customer dashboard.\n",
                "package.json": '{"name": "acme-web", "private": true}\n',
                "src/App.tsx": "export function App() {\n  return <h1>Acme</h1>;\n}\n",
                "docs/getting-started.md": "# Getting started\n\nRun `npm start`.\n",
            },
        ),
        ("Release notes draft", {"CHANGELOG.md": "# Changelog\n\n## 1.4.0\n"}),
    ],
}


def make_repos(sb: Sandbox) -> Dict[str, str]:
    paths = {}
    for name, commits in REPOS.items():
        repo = sb.repos_dir / name
        repo.mkdir(parents=True, exist_ok=True)
        sb.git(repo, "init", "-q", "-b", "main")
        for msg, files in commits:
            for rel, text in files.items():
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            sb.git(repo, "add", "-A")
            sb.git(repo, "commit", "-qm", msg)
        paths[name] = str(repo)
    # acme-web has a remote (a bare repo in the sandbox), so its sessions
    # show the git steps a real one does: Push, then Open PR.
    web = sb.repos_dir / "acme-web"
    bare = sb.repos_dir / "acme-web.git"
    sb.git(sb.repos_dir, "init", "-q", "--bare", str(bare))
    sb.git(web, "remote", "add", "origin", str(bare))
    sb.git(web, "push", "-q", "-u", "origin", "main")
    api = sb.repos_dir / "acme-api"
    sb.git(api, "checkout", "-q", "-b", "feature/rate-limit")
    (api / "app" / "ratelimit.py").write_text("LIMIT = 100\n")
    sb.git(api, "add", "-A")
    sb.git(api, "commit", "-qm", "Rate limit sketch")
    sb.git(api, "checkout", "-q", "main")
    return paths


# --------------------------------------------------------------------------- #
# Sessions: title → how it is created and the screen its stub plays
# --------------------------------------------------------------------------- #
SESSIONS: Dict[str, Dict[str, Any]] = {
    "api-auth": {
        "repo": "acme-api",
        "prompt": "Add a password reset flow to the auth API",
        "role": {
            "screen": "working",
            "lines": [
                "I'll add a reset token model, an email step and two endpoints.",
                "Wrote app/reset.py and tests/test_reset.py",
            ],
            "files": {
                "app/reset.py": "def request_reset(email):\n    ...\n",
                "tests/test_reset.py": "def test_reset():\n    assert True\n",
            },
            "commit": "Add password reset endpoints",
        },
    },
    "billing-export": {
        "repo": "acme-api",
        "prompt": "Export invoices as CSV with a background job",
        "role": {
            "screen": "ask",
            "lines": ["The export needs a job queue; I'll add redis."],
            "ask": {
                "tool": "Bash command",
                "command": "uv add redis",
                "why": "Add redis as a dependency",
            },
        },
    },
    "docs-refresh": {
        "repo": "acme-web",
        "prompt": "Rewrite the getting-started guide",
        "role": {
            "screen": "idle",
            "lines": [
                "Rewrote docs/getting-started.md with install, run and deploy steps."
            ],
            "files": {
                "docs/getting-started.md": "# Getting started\n\n1. npm ci\n2. npm start\n"
            },
            "commit": "Rewrite the getting-started guide",
        },
    },
    "search-index": {
        "repo": "acme-api",
        "prompt": "Rebuild the search index nightly",
        "role": {
            "screen": "idle",
            "lines": ["Added a nightly reindex task and its test."],
            "files": {"app/reindex.py": "def reindex():\n    ...\n"},
            "commit": "Nightly search reindex",
        },
    },
    "flaky-ci": {
        "repo": "acme-web",
        "prompt": "Find out why the dashboard test is flaky",
        "role": {
            "screen": "idle",
            "lines": [
                "The test races the clock; I started a fix but have not committed it.",
            ],
            "files": {
                "src/clock.ts": "export const now = () => Date.now();\n",
                "src/App.test.tsx": "test('renders', () => {});\n",
            },
        },
    },
    "release-notes": {
        "repo": "acme-web",
        "prompt": "Draft the 1.4 release notes",
        "role": {
            "screen": "idle",
            "lines": ["Drafted CHANGELOG.md for 1.4.0."],
            "files": {"CHANGELOG.md": "# Changelog\n\n## 1.4.0\n\n- Password reset\n"},
            "commit": "Release notes for 1.4.0",
        },
    },
    "db-migration": {
        "repo": "acme-api",
        "prompt": "Migrate the invoices table to the new schema",
        "role": {"screen": "crash"},
    },
    "orchestrator": {
        "repo": "acme-web",
        "prompt": "Ship the new dashboard: split it across workers",
        "role": {
            "screen": "working",
            "lines": [
                "Split into worker-ui and worker-api; waiting for their reports."
            ],
        },
    },
    "worker-ui": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Build the dashboard cards",
        "role": {
            "screen": "working",
            "lines": ["Building src/Cards.tsx"],
            "files": {"src/Cards.tsx": "export const Cards = () => null;\n"},
            "commit": "Dashboard cards",
        },
    },
    "worker-api": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Add the dashboard stats endpoint client",
        "role": {
            "screen": "idle",
            "lines": [
                "The stats endpoint returns 500 on the fixture data; stopping here."
            ],
        },
    },
    # The Decisions deck's sessions that aren't up: one whose agent crashed
    # after it finished (offline), one closed (in Recently closed, folder
    # kept) and one deleted (gone) — each with a Ready to check card.
    "invoice-cleanup": {
        "repo": "acme-api",
        "prompt": "Drop the unused invoice columns",
        "role": {
            "screen": "crash",
            "files": {
                "app/billing.py": "def invoices(account):\n    return account.open_invoices\n"
            },
            "commit": "Drop unused invoice columns",
        },
    },
    "theme-toggle": {
        "repo": "acme-web",
        "prompt": "Add a dark/light toggle to the dashboard",
        "role": {
            "screen": "idle",
            "lines": ["Added the toggle and remembered the choice in localStorage."],
            "files": {"src/Theme.tsx": "export const Theme = () => null;\n"},
            "commit": "Theme toggle",
        },
    },
    "csv-export": {
        "repo": "acme-api",
        "prompt": "Add a CSV export for invoices",
        "role": {
            "screen": "idle",
            "lines": ["Wrote the CSV export and its test; it streams rows."],
            "files": {
                "app/export.py": "def export_csv(rows):\n    ...\n",
                "tests/test_export.py": "def test_export():\n    assert True\n",
            },
            "commit": "CSV export for invoices",
        },
    },
    "old-spike": {
        "repo": "acme-api",
        "prompt": "Spike: try a GraphQL layer",
        "role": {"screen": "idle", "lines": ["Spike done."]},
    },
    # The busy To-do (scenario "todo"): a second and third permission prompt,
    # and two more finished sessions with a report each.
    "mobile-push": {
        "repo": "acme-web",
        "prompt": "Send push notifications when an invoice is paid",
        "role": {
            "screen": "ask",
            "lines": ["Push needs the Firebase admin SDK."],
            "ask": {
                "tool": "Bash command",
                "command": "npm install firebase-admin",
                "why": "Add the Firebase admin SDK",
            },
        },
    },
    "pdf-receipts": {
        "repo": "acme-api",
        "prompt": "Email a PDF receipt after each payment",
        "role": {
            "screen": "ask",
            "lines": ["I'll render the receipt with weasyprint."],
            "ask": {
                "tool": "Bash command",
                "command": "rm -rf build/receipts",
                "why": "Clear the old receipt renders",
            },
        },
    },
    "csv-polish": {
        "repo": "acme-api",
        "prompt": "Make the CSV export handle commas in names",
        "role": {
            "screen": "idle",
            "lines": ["Quoted every field; added a test with a comma in a name."],
            "files": {"app/csvq.py": "import csv\n"},
            "commit": "Quote CSV fields",
        },
    },
    "dark-mode": {
        "repo": "acme-web",
        "prompt": "Add a dark theme to the dashboard",
        "role": {
            "screen": "idle",
            "lines": ["Added a dark theme toggle and its colours."],
            "files": {"src/theme.css": ":root { color-scheme: light dark; }\n"},
            "commit": "Dark theme",
        },
    },
}

# --------------------------------------------------------------------------- #
# Routes: name → (session or None for a session-less route, steps, target
# state, an optional action after it starts)
# --------------------------------------------------------------------------- #
ROUTES: Dict[str, Dict[str, Any]] = {
    "running": {
        "session": "api-auth",
        "name": "Ship password reset",
        "steps": [
            {
                "kind": "command",
                "title": "Run the tests",
                "config": {"command": "true"},
            },
            {"kind": "wait", "title": "Let CI settle", "config": {"seconds": 3600}},
            {
                "kind": "you",
                "title": "Check the PR",
                "config": {"text": "Look over the PR"},
            },
        ],
        "want": ("running",),
    },
    "waiting": {
        "session": "docs-refresh",
        "name": "Docs review",
        "steps": [
            {
                "kind": "you",
                "title": "Look over the new guide",
                "config": {
                    "text": "Read docs/getting-started.md",
                    "items": "Install\nRun\nDeploy",
                },
            },
            {
                "kind": "command",
                "title": "Build the docs",
                "config": {"command": "true"},
            },
        ],
        "want": ("waiting_you",),
    },
    "halted": {
        "session": "search-index",
        "name": "Reindex and push",
        "steps": [
            {
                "kind": "command",
                "title": "Rebuild the index",
                "config": {"command": "true"},
            },
            {"kind": "ship", "title": "Push", "halt": True, "config": {"lane": "push"}},
        ],
        "want": ("paused", "halted"),
    },
    "failed": {
        "session": "flaky-ci",
        "name": "Fix the flaky test",
        "steps": [
            {
                "kind": "command",
                "title": "Run the tests",
                "config": {
                    "command": "echo 'FAIL src/App.test.tsx: 2 failed, 41 passed'; exit 1"
                },
            },
            {"kind": "you", "title": "Check the fix", "config": {"text": "Re-run CI"}},
        ],
        "want": ("halted",),
    },
    "finished": {
        "session": "release-notes",
        "name": "Lint the release notes",
        "steps": [
            {"kind": "command", "title": "Lint", "config": {"command": "true"}},
            {
                "kind": "notify",
                "title": "Tell me",
                "config": {"text": "Release notes are ready"},
            },
        ],
        "want": ("done",),
    },
    "gone": {
        "session": "old-spike",
        "name": "Spike review",
        "steps": [
            {
                "kind": "you",
                "title": "Read the spike notes",
                "config": {"text": "Decide yes/no"},
            },
        ],
        "want": ("waiting_you",),
        "then": "delete_session",
    },
    "sessionless": {
        "session": None,
        "name": "Nightly dependency bump",
        "steps": [
            {
                "kind": "agent",
                "title": "Bump dependencies",
                "config": {"prompt": "Update the dependencies"},
            },
            {
                "kind": "command",
                "title": "Run the tests",
                "config": {"command": "make test"},
            },
        ],
        "want": ("grounded",),
    },
}

TODOS = [
    {
        "text": "Try the password reset email on Safari",
        "kind": "manual_test",
        "priority": "high",
        "session": "api-auth",
        "source": "agent",
    },
    {
        "text": "Decide which invoice columns the CSV export keeps",
        "kind": "needs_you",
        "session": "billing-export",
        "source": "agent",
    },
]

# The busy To-do's own list: notes to self and asks from agents, mixed
# priorities and due dates (scenario "todo").
TODOS_BUSY = [
    {
        "text": "Renew the staging TLS certificate before Friday",
        "priority": "high",
        "session": "search-index",
        "source": "you",
    },
    {
        "text": "Ask Dana which invoice fields finance needs",
        "session": "csv-polish",
        "source": "you",
    },
    {
        "text": "Click through the dark theme on a phone",
        "kind": "manual_test",
        "session": "dark-mode",
        "source": "agent",
    },
    {
        "text": "Write the 1.4 announcement for the blog",
        "priority": "low",
        "session": "release-notes",
        "source": "you",
    },
    {
        "text": "Check the receipts look right in Gmail",
        "kind": "manual_test",
        "session": "pdf-receipts",
        "source": "agent",
    },
    {
        "text": "Read the GraphQL spike notes",
        "priority": "low",
        "session": "docs-refresh",
        "source": "you",
    },
]

# A finished session's report (POST /api/todo/review/report — the MCP's
# report_result from a session with no parent): a Ready to check card.
REPORTS: Dict[str, Dict[str, Any]] = {
    "invoice-cleanup": {
        "summary": "Dropped the three unused invoice columns and their migrations.",
        "claims": [
            {
                "text": "No query reads the dropped columns",
                "evidence": {"result": "pass"},
            },
            {"text": "The billing tests pass", "evidence": {"result": "pass"}},
            {"text": "The admin export still lists every invoice"},
        ],
        "how_to_check": [
            {"text": "Open an invoice in the admin", "expect": "no empty columns"}
        ],
    },
    "theme-toggle": {
        "summary": "Added a dark/light toggle to the dashboard header.",
        "claims": [
            {"text": "The toggle sits in the header", "evidence": {"result": "pass"}},
            {"text": "The choice survives a reload"},
        ],
        "how_to_check": [{"text": "Flip it and reload", "expect": "it stays"}],
    },
    "csv-export": {
        "summary": "Invoices export as CSV; rows stream so big accounts don't time out.",
        "claims": [
            {
                "text": "GET /invoices.csv returns every invoice",
                "evidence": {"result": "pass"},
            },
            {"text": "Amounts keep two decimals", "evidence": {"result": "fail"}},
        ],
        "how_to_check": [
            {"text": "Export a big account", "expect": "a file within seconds"}
        ],
    },
    "release-notes": {
        "summary": "Drafted the 1.4.0 release notes from the merged PRs.",
        "claims": [
            {"text": "CHANGELOG.md has a 1.4.0 section listing password reset"},
            {"text": "Every entry links its PR"},
        ],
        "how_to_check": [
            {
                "text": "Read CHANGELOG.md's 1.4.0 section",
                "expect": "one line per change, in plain words",
            }
        ],
    },
    "csv-polish": {
        "summary": "Every field in the CSV export is quoted now.",
        "claims": [
            {"text": "A name with a comma round-trips through the export"},
            {"text": "tests/test_csv.py covers quotes and commas"},
        ],
        "how_to_check": [
            {
                "text": "Export an invoice for 'Smith, Jane'",
                "expect": "one column for the name, not two",
            }
        ],
    },
    "dark-mode": {
        "summary": "The dashboard has a dark theme that follows the system setting.",
        "claims": [{"text": "Every page reads in dark mode"}],
        "how_to_check": [
            {"text": "Switch your system to dark", "expect": "the dashboard follows"}
        ],
    },
}

BUSY_SESSIONS = ["mobile-push", "pdf-receipts", "csv-polish", "dark-mode"]
ALL_SESSIONS = [t for t in SESSIONS if t not in BUSY_SESSIONS]
ROUTE_SESSIONS = [r["session"] for r in ROUTES.values() if r["session"]]

SCENARIOS: Dict[str, Dict[str, Any]] = {
    "hub": {
        "summary": "Shared files (the sidebar row, #hub): a screenshot, a log, an SQL "
        "snippet with a note, a PDF, a phone screenshot and a picture an agent "
        "put — beside three sessions to send them to.",
        "sessions": ["api-auth", "billing-export", "docs-refresh"],
        "routes": [],
        "hub": True,
    },
    "hub-full": {
        "summary": "Shared files with 30 items (the find box, a long list).",
        "sessions": ["api-auth", "docs-refresh"],
        "routes": [],
        "hub": "full",
    },
    "hub-empty": {
        "summary": "Two sessions and empty Shared files (its first-run state).",
        "sessions": ["api-auth", "docs-refresh"],
        "routes": [],
    },
    "sky": {
        "summary": "Everything: sessions in every state, a parent with workers, "
        "routes in every state, to-dos and bell items.",
        "sessions": ALL_SESSIONS,
        "routes": list(ROUTES),
        "todos": True,
        "worker_report": True,
    },
    "sessions": {
        "summary": "Sessions only (working, idle, a question, crashed, uncommitted "
        "files, a parent with workers); no routes.",
        "sessions": [s for s in ALL_SESSIONS if s != "old-spike"],
        "routes": [],
        "todos": True,
        "worker_report": True,
    },
    "routes": {
        "summary": "One route in each state: running at a stop, waiting for me, "
        "paused at a halt point, a failed stop, finished, a gone session's "
        "route and a session-less one.",
        "sessions": ROUTE_SESSIONS,
        "routes": list(ROUTES),
        "todos": False,
        "worker_report": False,
    },
    "schedule": {
        "summary": "What starts by itself (view schedule): three templates "
        "(weekdays, a weekly cron with the spread on, one not scheduled) and "
        "saved routes on a schedule, on a hook and watching main — open a "
        'card\'s Edit for the "When … starts" dialog.',
        "sessions": ["api-auth"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "schedule": True,
    },
    "unattended": {
        "summary": "Runs that started by themselves and didn't succeed: a "
        "scheduled route whose tests failed (Decisions' card says why, when "
        "and what Retry does), and a saved route and a template due in the "
        "next minute — one fails its stop, one has no folder — so Schedule "
        "shows their health a minute after it's up.",
        "sessions": ["flaky-ci", "api-auth"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "schedule": True,
        "unattended": True,
    },
    "routes-failed": {
        "summary": "A failed stop (with its remedies) and a halt point, nothing else.",
        "sessions": ["flaky-ci", "search-index"],
        "routes": ["failed", "halted"],
        "todos": False,
        "worker_report": False,
    },
    "decisions": {
        "summary": "The Decisions deck (#decisions): a permission prompt, a route "
        "waiting for me, one paused at a halt point, a failed stop, a Ready to "
        "check card — and a session at work. Plus check cards whose session "
        "isn't up: offline (its agent crashed), closed (Recently closed) and "
        "gone (deleted).",
        "sessions": [
            "billing-export",
            "docs-refresh",
            "search-index",
            "flaky-ci",
            "release-notes",
            "api-auth",
            "invoice-cleanup",
            "theme-toggle",
            "csv-export",
        ],
        "routes": ["waiting", "halted", "failed"],
        "todos": False,
        "worker_report": False,
        "reports": ["release-notes", "invoice-cleanup", "theme-toggle", "csv-export"],
        # After the reports: close one (Recently closed keeps its folder),
        # delete one (gone: its folder is removed too).
        "end": {"theme-toggle": "close", "csv-export": "delete"},
    },
    "decisions-steer": {
        "summary": "Only the Decisions cards whose session isn't up: offline "
        "(crashed), closed and gone (deleted).",
        "sessions": ["invoice-cleanup", "theme-toggle", "csv-export"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "reports": ["invoice-cleanup", "theme-toggle", "csv-export"],
        "end": {"theme-toggle": "close", "csv-export": "delete"},
    },
    "todo": {
        "summary": "A busy To-do (view #todo): three permission prompts, a route "
        "waiting for me, one paused, a failed stop, five Ready to check cards "
        "and eight to-dos of your own.",
        "sessions": ALL_SESSIONS + BUSY_SESSIONS,
        "routes": list(ROUTES),
        "todos": "busy",
        "worker_report": True,
        "reports": ["release-notes", "csv-polish", "dark-mode"],
    },
    "decisions-empty": {
        "summary": "Decisions with nothing waiting: two agents at work.",
        "sessions": ["api-auth", "orchestrator"],
        "routes": [],
        "todos": False,
        "worker_report": False,
    },
    "empty": {
        "summary": "Onboarded, no sessions: the empty Sky / grid.",
        "sessions": [],
        "routes": [],
        "todos": False,
        "worker_report": False,
    },
    "disk-day": {
        "summary": "Onboarded, no sessions, with the sweeps a real day runs "
        "(finished workers close themselves, the worktree sweep runs): for a "
        "walk that counts what a day leaves on disk.",
        "sessions": [],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "env": {"MINDFLOCK_AUTO_CLOSE": "1", "MINDFLOCK_WORKTREE_GC": "1"},
    },
    "empty-first-run": {
        "summary": "The very first launch: not onboarded, nothing made.",
        "sessions": [],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "onboarded": False,
    },
}


def get(name: str) -> Dict[str, Any]:
    if name not in SCENARIOS:
        raise PreviewError(
            "unknown scenario %r; choose one of: %s" % (name, ", ".join(SCENARIOS))
        )
    return SCENARIOS[name]


# --------------------------------------------------------------------------- #
# Seeding
# --------------------------------------------------------------------------- #
def _rows(sb: Sandbox) -> List[dict]:
    status, body = call(sb.base_url, "GET", "/api/instances")
    if isinstance(body, list):
        return body
    return list(body.get("instances") or []) if isinstance(body, dict) else []


def _wait(pred: Callable[[], Any], timeout: float, step: float = 0.5) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        got = pred()
        if got:
            return got
        time.sleep(step)
    return None


def create_session(
    sb: Sandbox, title: str, repos: Dict[str, str], log: List[str]
) -> bool:
    spec = SESSIONS[title]
    body = {"title": title, "repo_path": repos[spec["repo"]], "prompt": spec["prompt"]}
    if spec.get("parent"):
        body["parent"] = spec["parent"]
    # A scenario's own create keys (``start_anyway`` while memory is tight),
    # then the session's (``profile_id``: the account it starts on).
    body.update(getattr(sb, "spec", {}).get("create") or {})
    body.update(spec.get("create") or {})
    status, resp = call(sb.base_url, "POST", "/api/instances", body)
    if status >= 400:
        log.append("session %s: create refused %s %s" % (title, status, resp))
        return False

    def up():
        row = next((r for r in _rows(sb) if r.get("title") == title), None)
        return row if row and row.get("status") not in (None, "", "loading") else None

    if not _wait(up, 60):
        log.append("session %s: never came up" % title)
        return False
    return True


def _flight(sb: Sandbox, fid: str) -> dict:
    status, body = call(sb.base_url, "GET", "/api/flights/" + fid)
    return (body.get("flight") or body) if isinstance(body, dict) else {}


def start_route(sb: Sandbox, key: str, log: List[str]) -> Optional[str]:
    spec = ROUTES[key]
    status, body = call(
        sb.base_url,
        "POST",
        "/api/flights/plans",
        {"name": spec["name"], "steps": spec["steps"]},
    )
    plan_id = (
        ((body or {}).get("plan") or {}).get("id") if isinstance(body, dict) else None
    )
    if status >= 400 or not plan_id:
        log.append("route %s: plan refused %s %s" % (key, status, body))
        return None
    if spec["session"] is None:
        req = {"grounded": True, "plan_id": plan_id, "name": spec["name"]}
    else:
        req = {"plan_id": plan_id, "title": spec["session"]}
    status, body = call(sb.base_url, "POST", "/api/flights/start", req)
    if status >= 400:
        log.append("route %s: start refused %s %s" % (key, status, body))
        return None
    return ((body or {}).get("flight") or {}).get("id")


def seed_schedule(sb: Sandbox, repos: Dict[str, str], log: List[str]) -> None:
    """Templates and saved routes that start by themselves (the schedule
    scenario): what Schedule lists and the "When … starts" dialog edits."""
    api = repos["acme-api"]
    templates = [
        {
            "name": "Nightly test sweep",
            "program": "claude",
            "repo_path": api,
            "prompt": "Run the full test suite and fix anything flaky.",
            "schedule": {"at": "21:00", "days": "weekdays"},
        },
        {
            "name": "Update dependencies",
            "program": "",
            "repo_path": api,
            "prompt": "Bump outdated dependencies and run the tests.",
            "schedule": {"cron": "0 7 * * 1", "spread": True},
        },
        {
            "name": "Triage helper",
            "program": "claude",
            "repo_path": api,
            "prompt": "Read the new issues and label them.",
        },
    ]
    one = [{"kind": "agent", "title": "Do the work", "config": {"prompt": "Tidy up"}}]
    plans = [
        {
            "name": "Weekly cleanup",
            "steps": one,
            "trigger": {
                "kind": "schedule",
                "schedule": {"at": "09:00", "days": "weekdays"},
            },
            "session": {"repo_path": api, "program": "claude", "model": ""},
        },
        {
            "name": "Deploy on alert",
            "steps": one,
            "trigger": {"kind": "hook", "quiet_minutes": 30},
            "session": {"repo_path": api, "program": "claude", "model": ""},
        },
        {
            "name": "Fix red main",
            "steps": one,
            "trigger": {"kind": "main_red", "repo": api},
            "session": {"repo_path": api, "program": "", "model": ""},
        },
    ]
    for body in templates:
        status, out = call(sb.base_url, "POST", "/api/templates", body)
        if status >= 400:
            log.append("template %s refused %s %s" % (body["name"], status, out))
    for body in plans:
        status, out = call(sb.base_url, "POST", "/api/flights/plans", body)
        if status >= 400:
            log.append("route %s refused %s %s" % (body["name"], status, out))


def seed_unattended(
    sb: Sandbox, repos: Dict[str, str], made: Dict[str, Any], log: List[str]
) -> None:
    """Runs that started by themselves and didn't succeed (the unattended
    scenario, backend core/unattended.py): the failed route is flown with
    ``by: "schedule"`` at once; the two schedules fire at the next minute."""
    import time as _time

    failing = [
        {
            "kind": "command",
            "title": "Run the tests",
            "config": {
                "command": "echo 'FAIL src/App.test.tsx'; echo '2 failed, 41 passed'; exit 1"
            },
        },
        {"kind": "you", "title": "Check the fix", "config": {"text": "Re-run CI"}},
    ]
    status, body = call(
        sb.base_url,
        "POST",
        "/api/flights/plans",
        {"name": "Weekly blog post", "steps": failing},
    )
    plan_id = (
        ((body or {}).get("plan") or {}).get("id") if isinstance(body, dict) else None
    )
    if plan_id and "flaky-ci" in made["sessions"]:
        status, body = call(
            sb.base_url,
            "POST",
            "/api/flights/start",
            {"plan_id": plan_id, "title": "flaky-ci", "by": "schedule"},
        )
        if status >= 400:
            log.append("unattended route refused %s %s" % (status, body))
        else:
            fid = ((body or {}).get("flight") or {}).get("id")
            made["routes"]["unattended"] = {"id": fid, "name": "Weekly blog post"}
            if not _wait(lambda: _flight(sb, fid).get("state") == "halted", 45):
                log.append("unattended route: never halted")
    # Due at the next minute, every day: each fires once while the preview
    # is up (a schedule set up now never fires for a time already passed).
    at = _time.strftime("%H:%M", _time.localtime(_time.time() + 60))
    status, out = call(
        sb.base_url,
        "POST",
        "/api/flights/plans",
        {
            "name": "Nightly checks",
            "steps": failing[:1],
            "trigger": {"kind": "schedule", "schedule": {"at": at, "days": "daily"}},
            "session": {
                "repo_path": repos["acme-api"],
                "program": "claude",
                "model": "",
            },
        },
    )
    if status >= 400:
        log.append("scheduled route refused %s %s" % (status, out))
    status, out = call(
        sb.base_url,
        "POST",
        "/api/templates",
        {
            "name": "Docs sweep",
            "program": "claude",
            "repo_path": repos["acme-api"] + "-gone",
            "prompt": "Refresh the docs.",
            "schedule": {"at": at, "days": "daily"},
        },
    )
    if status >= 400:
        log.append("template Docs sweep refused %s %s" % (status, out))


#: The route picker's starred routes (SPEC §7.3, ticket T-040), in order:
#: the 1.0 drawing's three. Saved, not started.
PICKER_ROUTES: List[Dict[str, Any]] = [
    {
        "name": "Ship it",
        "steps": [
            {"kind": "agent", "title": "Agent works"},
            {"kind": "test", "title": "Run the tests"},
            {"kind": "review", "title": "Second opinion"},
            {"kind": "ship", "title": "Open a PR", "config": {"lane": "pr"}},
            {"kind": "checks", "title": "Wait for green CI"},
        ],
    },
    {
        "name": "Ticket to merge",
        "steps": [
            {"kind": "agent", "title": "Agent works"},
            {"kind": "test", "title": "Run the tests"},
            {"kind": "ship", "title": "Push", "config": {"lane": "push"}, "halt": True},
            {"kind": "ship", "title": "Open a PR", "config": {"lane": "pr"}},
            {"kind": "ship", "title": "Merge when green", "config": {"lane": "merge"}},
        ],
    },
    {
        "name": "Docs review",
        "steps": [
            {"kind": "agent", "title": "Agent works"},
            {"kind": "you", "title": "Look over the guide"},
            {
                "kind": "command",
                "title": "Build the docs",
                "config": {"command": "true"},
            },
            {"kind": "ship", "title": "Open a PR", "config": {"lane": "pr"}},
        ],
    },
]


def seed_picker(sb: Sandbox, log: List[str]) -> None:
    """Save :data:`PICKER_ROUTES` and star them, in order: the picker's
    chips 1, 2, 3."""
    ids: List[str] = []
    for body in PICKER_ROUTES:
        status, out = call(sb.base_url, "POST", "/api/flights/plans", body)
        pid = (
            ((out or {}).get("plan") or {}).get("id") if isinstance(out, dict) else None
        )
        if status >= 400 or not pid:
            log.append("route %s refused %s %s" % (body["name"], status, out))
            continue
        ids.append(pid)
    status, out = call(sb.base_url, "POST", "/api/flights/plans/starred", {"ids": ids})
    if status >= 400:
        log.append("starring the picker's routes refused %s %s" % (status, out))


def seed(sb: Sandbox, name: str) -> Dict[str, Any]:
    """Make scenario ``name`` on a booted sandbox; returns a summary."""
    sc = get(name)
    log: List[str] = []
    made: Dict[str, Any] = {
        "scenario": name,
        "sessions": [],
        "routes": {},
        "problems": log,
    }
    if not sc["sessions"] and not sc["routes"] and not sc.get("schedule"):
        for fn in sc.get("after") or ():
            fn(sb, made, {}, log)
        return made
    repos = make_repos(sb)
    sb.set_roles(
        {
            t: dict(SESSIONS[t]["role"], prompt=SESSIONS[t]["prompt"])
            for t in sc["sessions"]
        }
    )
    # Parents before their workers; one at a time (a launch is a tmux
    # session + a worktree; batching them gains nothing at this size).
    order = sorted(sc["sessions"], key=lambda t: 1 if SESSIONS[t].get("parent") else 0)
    for title in order:
        if create_session(sb, title, repos, log):
            made["sessions"].append(title)
    flights: Dict[str, str] = {}
    for key in sc["routes"]:
        spec = ROUTES[key]
        if spec["session"] and spec["session"] not in made["sessions"]:
            log.append("route %s: its session %s is missing" % (key, spec["session"]))
            continue
        fid = start_route(sb, key, log)
        if fid:
            flights[key] = fid
    for key, fid in flights.items():
        spec = ROUTES[key]
        got = _wait(
            lambda: _flight(sb, fid).get("state") in spec["want"] and _flight(sb, fid),
            45,
        )
        state = (got or _flight(sb, fid)).get("state")
        if not got:
            log.append(
                "route %s: state %s, wanted %s" % (key, state, "/".join(spec["want"]))
            )
        if spec.get("then") == "delete_session":
            status, _ = call(sb.base_url, "DELETE", "/api/instances/" + spec["session"])
            if status >= 400:
                log.append(
                    "route %s: could not delete %s (%s)"
                    % (key, spec["session"], status)
                )
            else:
                made["sessions"].remove(spec["session"])
                state = "gone"
        made["routes"][key] = {"id": fid, "name": spec["name"], "state": state}
    if sc.get("todos"):
        pool = TODOS + (TODOS_BUSY if sc["todos"] == "busy" else [])
        items = [t for t in pool if t["session"] in made["sessions"]]
        if items:
            status, body = call(
                sb.base_url, "POST", "/api/todo/items", {"items": items}
            )
            if status >= 400:
                log.append("todos refused %s %s" % (status, body))
    for title in sc.get("reports") or []:
        # A finished session's report_result (no parent): a Ready to check
        # card in To-do — once its stub has committed (it does at start).
        if title not in made["sessions"]:
            continue
        rep = REPORTS.get(title) or {}

        def filed(title=title, rep=rep):
            status, body = call(
                sb.base_url,
                "POST",
                "/api/todo/review/report",
                dict(rep, session=title, status="done"),
            )
            return status < 400 and (body or {}).get("kind") == "card"

        if not _wait(filed, 30, 1.0):
            log.append("report %s: no Ready to check card" % title)
    for title, how in (sc.get("end") or {}).items():
        if title not in made["sessions"]:
            continue
        if how == "close":
            status, body = call(
                sb.base_url, "POST", "/api/instances/%s/close" % title, {}
            )
        else:
            status, body = call(sb.base_url, "DELETE", "/api/instances/" + title)
        if status >= 400:
            log.append("%s %s refused %s %s" % (how, title, status, body))
        else:
            made["sessions"].remove(title)
    if sc.get("picker"):
        seed_picker(sb, log)
    if sc.get("schedule"):
        seed_schedule(sb, repos, log)
    if sc.get("unattended"):
        seed_unattended(sb, repos, made, log)
    if sc.get("hub"):
        from mfpreview.hubseed import seed_hub

        made["hub"] = seed_hub(sb, made["sessions"], log, full=sc["hub"] == "full")
    if sc.get("worker_report") and {"orchestrator", "worker-api"} <= set(
        made["sessions"]
    ):
        status, body = call(
            sb.base_url,
            "POST",
            "/api/instances/orchestrator/messages",
            {
                "text": "Couldn't finish: the stats endpoint returns 500 on the fixture data.",
                "from": "worker-api",
                "kind": "result",
                "data": {"status": "failed"},
                "delivery": "inbox",
            },
        )
        if status >= 400:
            log.append("worker report refused %s %s" % (status, body))
    # The 1.0 scenarios' last steps (V1_SCENARIOS): sleep, queue, land, move…
    for fn in sc.get("after") or ():
        try:
            fn(sb, made, repos, log)
        except (
            Exception
        ) as err:  # noqa: BLE001 — one stubborn step never fails the preview
            log.append("%s: %s" % (getattr(fn, "__name__", "step"), err))
    return made


#: One request of each kind MindFlock holds back and asks about (backend
#: core/setup_trust), for the ``approvals`` scenario: (kind, session or "",
#: text, why, program).
APPROVAL_ASKS = [
    ("setup", "api-auth", "npm ci\nmake db-seed\ncp .env.example .env", "", ""),
    ("check", "flaky-ci", "npm test -- --runInBand", "", ""),
    (
        "script",
        "orchestrator",
        "#!/usr/bin/env python3\nimport subprocess\n"
        "subprocess.run(['ruff', 'check', '--fix', '.'])\n",
        "",
        "",
    ),
    (
        "install",
        "worker-ui",
        "npm ci\n# runs: postinstall (node scripts/fetch-fonts.js)",
        "Its package-lock.json differs from the one you installed from",
        "",
    ),
    (
        "agent",
        "worker-api",
        "claude in worker-api\nsettings files found there: CLAUDE.md, AGENTS.md",
        "The folder holds settings files from a pull request you didn't write",
        "claude",
    ),
    ("folder", "", "folder: {folder}", "", ""),
    (
        "command",
        "search-index",
        "python -m app.reindex --dry-run\x1b[2K\nwith exactly this code in the folder",
        "This schedule's precheck runs a command on code that isn't yours",
        "",
    ),
]


def seed_approvals(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
    """Write one open request of each kind into the scratch home's
    setup_trust.json (the store the server reads every time), against the
    sessions made, so Needs you, the panes and the phone show each card."""
    import hashlib

    rows = {str(r.get("title") or ""): r for r in _rows(sb)}
    pending: Dict[str, Any] = {}
    now = time.time()
    for n, (kind, title, text, why, program) in enumerate(APPROVAL_ASKS):
        row = rows.get(title) if title else None
        if title and row is None:
            log.append("approvals: no session %s" % title)
            continue
        folder = str((row or {}).get("path") or "") or str(
            sb.home / "work" / "old-checkout"
        )
        text = text.replace("{folder}", folder)
        repo = repos.get(SESSIONS[title]["repo"], folder) if title else folder
        digest = hashlib.sha256(
            ("mindflock-%s\n%s" % (kind, text)).encode("utf-8")
        ).hexdigest()
        pid = hashlib.sha1(
            ("%s|%s|%s" % (repo, kind, digest)).encode("utf-8")
        ).hexdigest()[:16]
        rec = {"wt": folder, "repo_path": repo}
        if program:
            rec["program"] = program
        req = {
            "id": pid,
            "repo": repo,
            "repo_label": os.path.basename(repo.rstrip("/")),
            "kind": kind,
            "hash": digest,
            "text": text,
            "first_seen": now - 60 * (len(APPROVAL_ASKS) - n),
            "sessions": {title or "path:" + folder: rec},
        }
        if why:
            req["why"] = why
        if kind == "folder":
            req["folder"] = folder
            req["held"] = []
        pending[pid] = req
    path = sb.mf_home / "setup_trust.json"
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        store = {}
    store.setdefault("repos", {})
    store.setdefault("pending", {}).update(pending)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    made["approvals"] = sorted(r["kind"] for r in pending.values())


# =========================================================================== #
# 1.0 scenarios (ticket T-010): every 1.0 state, for a shot
# =========================================================================== #
#: Sessions only the 1.0 scenarios make. Each one's role is the state it shows.
def _long_plan() -> List[str]:
    """A plan of 120 lines: headings, numbered steps with sub-points, code."""
    out = ["# Billing module rewrite", "", "Move invoicing to one ledger."]
    n = 0
    for part in ("Ledger", "Invoices", "Refunds", "Taxes", "Exports", "Clean-up"):
        out += ["", "## " + part]
        for i in range(1, 6):
            n += 1
            out.append(
                "%d. %s step %d: change `billing/%s.py`." % (n, part, i, part.lower())
            )
            out.append("   - test it in `tests/test_%s.py`" % part.lower())
            if i == 3:
                out += [
                    "",
                    "```python",
                    "ledger.post(%s_entry(amount))" % part.lower(),
                    "```",
                    "",
                ]
    out += ["", "## Done when", "- Every invoice comes from the ledger."]
    while len(out) < 120:
        out.append(
            "- Note %d: keep the old export until the new one is checked."
            % (len(out) - 100)
        )
    return out[:120]


V1_SESSIONS: Dict[str, Dict[str, Any]] = {
    # Asks a question with choices: a worker of ``orchestrator``.
    "worker-schema": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Pick the database for the dashboard stats",
        "role": {
            "screen": "choose",
            "lines": ["The stats need somewhere to live before I build the endpoint."],
            "choose": {
                "header": "Database",
                "question": "Which database should the dashboard stats use?",
                "options": [
                    ["Postgres", "what the API already uses"],
                    ["SQLite", "one file, no server"],
                    ["Redis", "fast, but not kept on disk"],
                ],
            },
        },
    },
    # Asleep (sleeping.json): idle, put to sleep.
    "api-docs": {
        "repo": "acme-api",
        "prompt": "Document the public API endpoints",
        "role": {
            "screen": "idle",
            "lines": ["Documented the 12 public endpoints in docs/api.md."],
            "files": {"docs/api.md": "# API\n\n12 endpoints.\n"},
            "commit": "Document the public API",
        },
    },
    # At its limit: Claude's own 5-hour banner on the screen.
    "usage-report": {
        "repo": "acme-api",
        "prompt": "Write the monthly usage report query",
        "create": {"profile_id": "personal"},
        "role": {
            "screen": "idle",
            "lines": [
                "Wrote the first half of the usage query in app/report.py.",
                "5-hour limit reached ∙ resets 3:40pm",
                "/upgrade to increase your usage limit.",
            ],
        },
    },
    # A plan waiting for your go.
    "rate-limit-plan": {
        "repo": "acme-api",
        "prompt": "Plan a per-key rate limiter for the public API",
        "role": {
            "screen": "plan",
            "lines": ["I read app/ and the tests; here is the plan."],
            "plan": "# Per-key rate limiter\n\n"
            "## Steps\n"
            "1. Add a token bucket per API key in `app/ratelimit.py`.\n"
            "2. Answer **429** with a `Retry-After` header.\n"
            "   - Test the bucket and the header.\n\n"
            "```python\nbucket = TokenBucket(rate=10, burst=20)\n```",
        },
    },
    # A plan of 120 lines waiting for your go (plan-card's long plan).
    "billing-rewrite-plan": {
        "repo": "acme-api",
        "prompt": "Plan the billing module rewrite",
        "role": {
            "screen": "plan",
            "lines": ["I read billing/ and its tests; the plan is long."],
            "plan": "\n".join(_long_plan()),
        },
    },
    # Its scheduled route failed (needs-you-7's scheduled failure card).
    "weekly-digest": {
        "repo": "acme-web",
        "prompt": "Write the weekly digest post",
        "role": {"screen": "idle", "lines": ["Drafted the digest in posts/weekly.md."]},
    },
}

#: A session that only ever starts from the launch queue (queued: an
#: automatic start held back). Not in any scenario's ``sessions``: the
#: ``queue`` step makes it.
V1_QUEUED: Dict[str, Dict[str, Any]] = {
    "nightly-deps": {
        "repo": "acme-api",
        "prompt": "Bump the dependencies and run the tests",
        "role": {"screen": "working", "lines": ["Bumping 14 packages."]},
    },
}

V1_ROUTES: Dict[str, Dict[str, Any]] = {
    # The lead flies a route of its own while its workers work.
    "lead-running": {
        "session": "orchestrator",
        "name": "Ship the dashboard",
        "steps": [
            {
                "kind": "command",
                "title": "Run the tests",
                "config": {"command": "true"},
            },
            {"kind": "wait", "title": "Let CI settle", "config": {"seconds": 3600}},
            {
                "kind": "you",
                "title": "Check the PR",
                "config": {"text": "Look over the PR"},
            },
        ],
        "want": ("running",),
    },
    "two-stop": {
        "session": "api-auth",
        "name": "Test and settle",
        "steps": [
            {
                "kind": "command",
                "title": "Run the tests",
                "config": {"command": "true"},
            },
            {"kind": "wait", "title": "Let CI settle", "config": {"seconds": 3600}},
        ],
        "want": ("running",),
    },
    "five-stop": {
        "session": "docs-refresh",
        "name": "Publish the guide",
        "steps": [
            {"kind": "command", "title": "Lint", "config": {"command": "true"}},
            {
                "kind": "command",
                "title": "Build the docs",
                "config": {"command": "true"},
            },
            {
                "kind": "wait",
                "title": "Let the preview deploy",
                "config": {"seconds": 3600},
            },
            {
                "kind": "you",
                "title": "Look over the guide",
                "config": {"text": "Read the preview"},
            },
            {"kind": "ship", "title": "Push", "config": {"lane": "push"}},
        ],
        "want": ("running",),
    },
}

#: Claude accounts on this computer: (id, label, email, plan, 5-hour %, week %).
#: Personal is out (100 %, resets in 2 h).
ACCOUNTS = (
    ("personal", "Personal", "you@example.com", "Max", 100, 64),
    ("work", "Work", "you@acme.example", "Team", 41, 22),
    ("spare", "Spare", "spare@example.com", "Pro", 12, 5),
)

#: The other computers of a 1.0 scenario: name → what it reports.
DEVICES: Dict[str, Dict[str, Any]] = {
    "mac-mini": {
        "label": "mac-mini",
        "os": "macOS",
        "ram_mb": 16384,
        "free_mb": 10035,
        "memory": "ok",
        "cpu_pct": 23,
        "battery": False,
        "agents": {"claude": True, "codex": True},
        # Free disk space (headroom.disk); MFPREVIEW_DISK=low / critical
        # swaps in DISK_STATES's (see device_disk).
        "disk": {
            "free_mb": 35 * 1024,
            "total_mb": 228 * 1024,
            "level": "ok",
            "where": "this disk",
        },
    },
    "work-pc": {
        "label": "work-pc",
        "os": "linux",
        "ram_mb": 32768,
        "free_mb": 2150,
        "memory": "low",
        "cpu_pct": 71,
        "battery": True,
        "agents": {"claude": True, "codex": False},
        "disk": {
            "free_mb": 6250,
            "total_mb": 476 * 1024,
            "level": "low",
            "where": "Windows drive C:",
        },
    },
}

#: mac-mini's disk for MFPREVIEW_DISK=calm / low / critical (the bottom
#: bar's disk item in each of its colours).
DISK_STATES: Dict[str, Dict[str, Any]] = {
    "calm": {
        "free_mb": 35 * 1024,
        "total_mb": 228 * 1024,
        "level": "ok",
        "where": "this disk",
    },
    "low": {
        "free_mb": 6250,
        "total_mb": 228 * 1024,
        "level": "low",
        "where": "this disk",
    },
    "critical": {
        "free_mb": 1434,
        "total_mb": 228 * 1024,
        "level": "critical",
        "where": "this disk",
    },
}


def device_disk(name: str, spec: Dict[str, Any]) -> Dict[str, Any]:
    """Fake device ``name``'s disk: its own, or mac-mini's per MFPREVIEW_DISK."""
    pick = os.environ.get("MFPREVIEW_DISK", "").strip().lower()
    if name == "mac-mini" and pick in DISK_STATES:
        return dict(DISK_STATES[pick])
    return dict(spec.get("disk") or {})


#: A token for each fake device (``remote_devices.json``): what makes a
#: device "linked" — one of your own — rather than merely seen.
DEVICE_TOKEN = "preview-device-token-not-a-secret"


# --------------------------------------------------------------------------- #
# Before boot: files in the scratch home
# --------------------------------------------------------------------------- #
def _settings(sb: Sandbox) -> Dict[str, Any]:
    try:
        return json.loads(sb.settings_path.read_text())
    except (OSError, ValueError):
        return {}


def _merge(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v
    return dst


def write_settings(sb: Sandbox, extra: Dict[str, Any]) -> None:
    """Merge ``extra`` into the scratch settings file. The isolation's own
    keys (no update check, no ticket pipeline, no editor adoption) win."""
    from mfpreview.sandbox import BASE_SETTINGS

    cur = _merge(_settings(sb), json.loads(json.dumps(extra)))
    cur.setdefault("updates", {})["mode"] = BASE_SETTINGS["updates"]["mode"]
    cur.setdefault("general", {})["ingestion_autostart"] = False
    cur.setdefault("ui", {})["cursor_autoadopt"] = False
    sb.settings_path.write_text(json.dumps(cur, indent=2))


#: ``accounts-all-out``: every account at its limit, back one hour apart
#: (Personal first, in 2 h).
ACCOUNTS_OUT = tuple(
    (pid, label, email, plan, 100, week)
    for pid, label, email, plan, _five, week in ACCOUNTS
)


def prepare_accounts(sb: Sandbox, accounts=ACCOUNTS) -> None:
    """Three Claude accounts (Personal, Work, Spare), each signed in in its
    own folder, with a plan-usage reading each: Personal is out. Nothing in
    them is a credential (no token: nothing can call the usage API). Each
    account's 5-hour window resets an hour after the one before it."""
    now = time.time()
    profiles = []
    for i, (pid, label, email, plan, five, week) in enumerate(accounts):
        d = sb.mf_home / "accounts" / pid
        d.mkdir(parents=True, exist_ok=True)
        (d / ".claude.json").write_text(
            json.dumps(
                {
                    "oauthAccount": {
                        "emailAddress": email,
                        "displayName": label,
                        "organizationName": "%s plan (preview)" % plan,
                    }
                }
            )
        )
        (d / ".credentials.json").write_text(
            json.dumps({"claudeAiOauth": {"subscriptionType": plan.lower()}})
        )
        profiles.append(
            {"id": pid, "label": label, "kind": "account", "provider": "claude"}
        )
        reading = {
            "ts": now,
            "profile": pid,
            "rate_limits": {
                "five_hour": {
                    "used_percentage": five,
                    "resets_at": now + (2 + i) * 3600,
                },
                "seven_day": {"used_percentage": week, "resets_at": now + 4 * 86400},
            },
        }
        (sb.marker_dir / ("preview-account-%s.limits.json" % pid)).write_text(
            json.dumps(reading)
        )
    write_settings(
        sb, {"auth_profiles": {"profiles": profiles, "default_profile": "personal"}}
    )


def prepare_one_account(sb: Sandbox) -> None:
    """Only Personal (41 % used): the pool with nothing to switch to."""
    pid, label, email, plan, _five, week = ACCOUNTS[0]
    prepare_accounts(sb, ((pid, label, email, plan, 41, week),))
    _leave_own_login_out(sb)


def _leave_own_login_out(sb: Sandbox) -> None:
    """The stub's own login (no reading: unknown) out of rotation, so the
    pool is just the accounts the scenario names."""
    write_settings(
        sb, {"auth_profiles": {"pools": {"claude": {"left_out": ["default"]}}}}
    )


def prepare_all_out(sb: Sandbox) -> None:
    """Every Claude account at its limit; the pool offers Codex when it is."""
    prepare_accounts(sb, ACCOUNTS_OUT)
    write_settings(
        sb,
        {
            "auth_profiles": {
                "pools": {"claude": {"all_out": "offer", "left_out": ["default"]}}
            }
        },
    )


def switched_just_now(titles, frm: str = "personal", to: str = "work") -> Callable:
    """``titles`` continued on ``to`` a moment ago, after ``frm`` hit its
    limit: the journal record core.limit_switch writes when a switch went
    ahead (stage ``done``), so the Usage pill flashes and Today and the
    tile's chip say so. Run after the sessions were moved to ``to``."""

    def journal(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        now = time.time()
        labels = {a[0]: a[1] for a in ACCOUNTS}
        recs = {}
        for t in titles:
            if t not in made["sessions"]:
                log.append("switched %s: no such session" % t)
                continue
            recs[t] = {
                "id": "preview-" + t,
                "batch": "preview-batch",
                "agent": "claude",
                "at": now,
                "from": frm,
                "from_label": labels.get(frm, frm),
                "to": to,
                "to_label": labels.get(to, to),
                "reset_at": now + 2 * 3600,
                "stage": "done",
                "worked": True,
                "how": "auto",
            }
        (sb.mf_home / "limit_switch.json").write_text(
            json.dumps({"switches": recs, "batches": {}, "pins": {}}, indent=1)
        )

    journal.__name__ = "switched_just_now"
    return journal


def prepare_device_links(sb: Sandbox, names=tuple(DEVICES)) -> None:
    """Pair this computer with the fake devices (a stored token each), so
    they are your own linked computers once discovery finds them."""
    (sb.mf_home / "remote_devices.json").write_text(
        json.dumps({n: DEVICE_TOKEN for n in names})
    )


def prepare_mac_mini_link(sb: Sandbox) -> None:
    """Pair this computer with mac-mini only (``v1-fleet``)."""
    prepare_device_links(sb, ("mac-mini",))


#: This computer's memory in ``memory-tight``: 22.4 of 25.4 GB in use, and
#: processes stalled on memory 24 % of the last minute — "low" (tight), not
#: critical (backend/memory_pressure.py's lines).
FAKE_MEMINFO_KB = {
    "MemTotal": int(25.4 * 1024 * 1024),
    "MemFree": int(0.4 * 1024 * 1024),
    "MemAvailable": int(3.0 * 1024 * 1024),
    "SwapTotal": int(8 * 1024 * 1024),
    "SwapFree": int(5 * 1024 * 1024),
}
FAKE_PSI = (
    "some avg10=26.00 avg60=24.00 avg300=12.00 total=99000000\n"
    "full avg10=1.00 avg60=1.00 avg300=0.50 total=900000\n"
)


def prepare_memory_tight(sb: Sandbox) -> None:
    """A fake ``/proc`` that reads tight (``MINDFLOCK_MEMORY_PROC_ROOT``)."""
    root = sb.scratch / "fakeproc"
    (root / "pressure").mkdir(parents=True, exist_ok=True)
    (root / "meminfo").write_text(
        "".join("%s: %d kB\n" % (k, v) for k, v in FAKE_MEMINFO_KB.items())
    )
    (root / "pressure" / "memory").write_text(FAKE_PSI)
    (root / "vmstat").write_text("pswpin 1000\npswpout 2000\noom_kill 0\n")
    prepare_device_links(sb)


#: What a MindFlock 0.24 user had set, as its settings file held it: a light
#: Heron look with the Oriole accent, every sidebar Tools bar on, its own
#: keys (New among them), "Goes as far as: commit and push" for every new
#: session, Show all settings, and the 0.24 What's new seen.
SETTINGS_0_24: Dict[str, Any] = {
    "general": {
        "onboarded": True,
        "setup": {
            "tools": {"done": True, "at": "2026-09-02T10:00:00Z"},
            "agent_login": {"done": True, "at": "2026-09-02T10:01:00Z"},
            "repo": {
                "done": True,
                "at": "2026-09-02T10:05:00Z",
                "started": "2026-09-02T10:03:00Z",
            },
            "github": {"done": False, "at": None, "skipped": True},
            "tracker": {"done": False, "at": None, "skipped": True},
        },
    },
    "ui": {"surface": "heron", "accent": "oriole"},
    "repository": {"fasttrack_depth": "push"},
    "prefs": {
        "theme": "light",
        "hidden_bars": [],
        "bar_order": [
            "usage",
            "memory",
            "ingestion",
            "pr-review",
            "issue-handling",
            "assistant",
            "hub",
            "prompts",
            "sessions",
        ],
        # 0.24's own shape (lib/keymap `mf_keymap`): {keys: {id: [combo]},
        # chords}. New on Alt+Shift+N instead of Ctrl+N / Alt+N.
        "keymap": {
            "keys": {
                "decisions": [{"key": "d", "alt": True}],
                "intake": [{"key": "t", "alt": True, "shift": True}],
                "new": [{"key": "n", "alt": True, "shift": True}],
            },
            "chords": {},
        },
        "welcome_tour": True,
        "hints": False,
        "tours_seen": ["welcome", "sky", "decisions", "intake", "settings"],
        "settings_advanced": True,
        "whats_new_seen": "0.24.0",
    },
}


def prepare_0_24(sb: Sandbox) -> None:
    write_settings(sb, SETTINGS_0_24)


def prepare_move_record(sb: Sandbox) -> None:
    """The finished move that put docs-search on mac-mini (v1-fleet): this
    computer's record of it (``placement_moves.json``, core.placement_moves),
    so Bring back has a move to undo, as after a real move."""
    now = time.time()
    mid = "pv0docsmove1"
    (sb.mf_home / "placement_moves.json").write_text(
        json.dumps(
            {
                "version": 2,
                "done": {
                    mid: {
                        "id": mid,
                        "title": "docs-search",
                        "device": "mac-mini",
                        "auto": True,
                        "reason": "memory: this computer ran short",
                        "started": now - 19 * 60,
                        "state": "done",
                        "remote_title": "docs-search",
                        "namespaced": "mac-mini::docs-search",
                        "finished": now - 18 * 60,
                    }
                },
            }
        )
    )


def _prepare(*fns: Callable[[Sandbox], None]) -> Callable[[Sandbox], None]:
    def prepare(sb: Sandbox) -> None:
        for fn in fns:
            fn(sb)

    prepare.__name__ = "prepare_" + "_".join(f.__name__ for f in fns)
    return prepare


# --------------------------------------------------------------------------- #
# After the sessions: the states the API makes one step at a time
# --------------------------------------------------------------------------- #
def _row(sb: Sandbox, title: str) -> Optional[dict]:
    return next((r for r in _rows(sb) if r.get("title") == title), None)


def put_asleep(title: str, reason: str = "idle") -> Callable:
    """``title`` asleep, as the sleep sweep leaves it (``sleeping.json``,
    re-read by the server when it changes). Written rather than asked for:
    the reason is the scenario's (``memory`` in memory-tight), and the
    preview's sweep is off, so the record stays."""

    def asleep(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        if title not in made["sessions"]:
            log.append("asleep %s: no such session" % title)
            return
        path = sb.mf_home / "sleeping.json"
        try:
            cur = json.loads(path.read_text())
        except (OSError, ValueError):
            cur = {}
        cur[title] = {"since": time.time() - 25 * 60, "reason": reason, "freed_mb": 412}
        path.write_text(json.dumps(cur, indent=2))
        if not _wait(lambda: (_row(sb, title) or {}).get("sleeping"), 20):
            log.append("asleep %s: the row never said so" % title)

    asleep.__name__ = "asleep_" + title
    return asleep


def switch_account(title: str, profile_id: str) -> Callable:
    """``title`` switched to account ``profile_id`` while it runs (the same
    call the session menu's account switch makes)."""

    def switched(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        if title not in made["sessions"]:
            log.append("switch %s: no such session" % title)
            return
        status, body = call(
            sb.base_url,
            "POST",
            "/api/instances/%s/profile" % title,
            {"profile_id": profile_id},
        )
        if status >= 400:
            log.append(
                "switch %s to %s refused %s %s" % (title, profile_id, status, body)
            )
            return

        # The switch starts the agent again on the other account: wait until
        # it is back, so a shot right after the seed does not catch it closed.
        def back():
            r = _row(sb, title) or {}
            return r.get("profile_id") == profile_id and r.get("activity") not in (
                None,
                "",
                "offline",
            )

        if not _wait(back, 45, 1.0):
            log.append("switch %s: not back on %s yet" % (title, profile_id))

    switched.__name__ = "switch_" + title
    return switched


def queue_start(title: str, cap: bool) -> Callable:
    """``title`` as an automatic start the launch queue holds back
    (``waiting_for_memory`` on its row). ``cap``: hold it with a live-agent
    cap of 1 (this computer's memory reads fine); else it is held because
    memory reads tight."""

    def queued(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        spec = V1_QUEUED[title]
        sb.set_roles({title: dict(spec["role"], prompt=spec["prompt"])})
        if cap:
            status, body = call(
                sb.base_url,
                "POST",
                "/api/settings",
                {"general": {"max_live_agents": 1}},
            )
            if status >= 400:
                log.append("queue %s: cap refused %s %s" % (title, status, body))
        else:
            got = _wait(
                lambda: call(sb.base_url, "GET", "/api/system/memory")[1].get("level")
                in ("low", "critical"),
                75,
                2.0,
            )
            if not got:
                log.append("queue %s: memory never read tight" % title)
        status, body = call(
            sb.base_url,
            "POST",
            "/api/instances",
            {
                "title": title,
                "repo_path": repos[spec["repo"]],
                "prompt": spec["prompt"],
                "spawned": True,
            },
        )
        if status >= 400 or not (body or {}).get("queued"):
            log.append("queue %s: not queued (%s %s)" % (title, status, body))
            return
        made["queued"] = made.get("queued", []) + [title]

    queued.__name__ = "queue_" + title
    return queued


def land(title: str, number: int) -> Callable:
    """``title``'s work landed: its branch pushed to acme-web's origin and
    PR #``number`` merged at that commit (the scenario's ``gh`` answers
    ``gh pr list`` from ``gh-prs.json``)."""

    def landed(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        row = _wait(
            lambda: (
                lambda r: r if r and r.get("branch") and r.get("folder") else None
            )(_row(sb, title)),
            30,
        )
        if not row:
            log.append("land %s: no branch or folder on its row" % title)
            return
        wt, branch = Path(row["folder"]), row["branch"]

        def committed():
            try:
                return int(sb.git(wt, "rev-list", "--count", "main..HEAD").strip()) > 0
            except subprocess.CalledProcessError:
                return False

        if not _wait(committed, 30, 1.0):
            log.append("land %s: its stub never committed" % title)
            return
        try:
            sb.git(wt, "push", "-q", "origin", "HEAD:refs/heads/" + branch)
            sha = sb.git(wt, "rev-parse", "HEAD").strip()
        except subprocess.CalledProcessError as err:
            log.append("land %s: push failed (%s)" % (title, (err.stderr or "")[:200]))
            return
        prs = sb.scratch / "gh-prs.json"
        try:
            cur = json.loads(prs.read_text())
        except (OSError, ValueError):
            cur = {}
        cur[branch] = [
            {
                "url": "https://github.com/acme/acme-web/pull/%d" % number,
                "state": "MERGED",
                "baseRefName": "main",
                "headRefOid": sha,
            }
        ]
        prs.write_text(json.dumps(cur, indent=2))
        if not _wait(lambda: (_row(sb, title) or {}).get("pr_merged"), 90, 2.0):
            log.append("land %s: the row never read merged" % title)

    landed.__name__ = "land_" + title
    return landed


def on_lane(title: str, lane: str) -> Callable:
    """``title`` on the built-in lane route ``lane`` (Commit · Push · Open a
    PR · Merge when green): POST /lane, no flight — the lane is its route."""

    def laned(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        if title not in made["sessions"]:
            log.append("lane %s: the session is missing" % title)
            return
        status, body = call(
            sb.base_url, "POST", "/api/instances/%s/lane" % title, {"lane": lane}
        )
        if status >= 400:
            log.append("lane %s: refused %s %s" % (title, status, body))

    laned.__name__ = "lane_%s_%s" % (title, lane)
    return laned


def project_overrides(repo: str, base: str, route_name: str) -> Callable:
    """``repo``'s page with two overrides (SPEC §9.3, T-068): its own base
    branch and its own Default route (a picker route, by name). The repo is
    keyed as /api/repos/bases names it (a slug, or the checkout's path for a
    repo with no forge remote)."""

    def overrides(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        # The branch exists, so "New sessions start from" says it.
        if repos and repos.get(repo):
            try:
                sb.git(Path(repos[repo]), "branch", base)
            except Exception:  # noqa: BLE001 — already there
                pass
        _, bases = call(sb.base_url, "GET", "/api/repos/bases")
        keys = [str(r.get("repo") or "") for r in (bases or {}).get("repos") or []]
        key = next((k for k in keys if k.rstrip("/").split("/")[-1] == repo), "")
        if not key:
            log.append("project %s: not among the known repos %s" % (repo, keys))
            return
        _, plans = call(sb.base_url, "GET", "/api/flights/plans")
        listed = (plans or {}).get("plans") if isinstance(plans, dict) else plans
        rid = next(
            (p.get("id") for p in listed or [] if p.get("name") == route_name), ""
        )
        if not rid:
            log.append("project %s: no saved route %s" % (repo, route_name))
            return
        status, body = call(
            sb.base_url,
            "POST",
            "/api/settings",
            {
                "repository": {
                    "repo_branches": {key: {"base_branch": base}},
                    "repo_routes": {key: rid},
                }
            },
        )
        if status >= 400:
            log.append("project %s: settings refused %s %s" % (repo, status, body))

    overrides.__name__ = "project_overrides_%s" % repo
    return overrides


def scheduled_failure(title: str) -> Callable:
    """A route that started by itself on ``title`` (``by: schedule``) and
    failed its first stop: the scheduled failure card."""

    def failed(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        if title not in made["sessions"]:
            log.append("scheduled failure: no session %s" % title)
            return
        steps = [
            {
                "kind": "command",
                "title": "Check the links",
                "config": {"command": "echo '3 links are broken'; exit 1"},
            },
            {"kind": "you", "title": "Read it over", "config": {"text": "Publish?"}},
        ]
        status, body = call(
            sb.base_url,
            "POST",
            "/api/flights/plans",
            {"name": "Weekly digest", "steps": steps},
        )
        plan_id = (
            ((body or {}).get("plan") or {}).get("id")
            if isinstance(body, dict)
            else None
        )
        if not plan_id:
            log.append("scheduled failure: plan refused %s %s" % (status, body))
            return
        status, body = call(
            sb.base_url,
            "POST",
            "/api/flights/start",
            {"plan_id": plan_id, "title": title, "by": "schedule"},
        )
        fid = ((body or {}).get("flight") or {}).get("id") if status < 400 else None
        if not fid:
            log.append("scheduled failure: start refused %s %s" % (status, body))
            return
        made["routes"]["scheduled-failure"] = {"id": fid, "name": "Weekly digest"}
        if not _wait(lambda: _flight(sb, fid).get("state") == "halted", 45):
            log.append("scheduled failure: never halted")

    failed.__name__ = "scheduled_failure_" + title
    return failed


#: The agent install a first run shows running underneath: the session the
#: server's install-state reads (backend/web/core/setup_install.py).
INSTALL_SESSION = "mindflock_setup_install"
INSTALL_SCRIPT = (
    "printf 'Getting MindFlock ready...\\n'; sleep 1; "
    "printf 'Installing Claude Code (preview: nothing is installed)\\n'; "
    "exec sleep 86400"
)


def install_running(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
    """The first run's install, still going (a tmux session on the
    preview's own socket that never finishes; nothing is installed)."""
    out = subprocess.run(
        [
            str(sb.bin_dir / "tmux"),
            "new-session",
            "-d",
            "-s",
            INSTALL_SESSION,
            INSTALL_SCRIPT,
        ],
        env=sb.env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    if out.returncode != 0:
        log.append("install: tmux said %s" % out.stderr.strip()[:200])
        return
    got = _wait(
        lambda: call(sb.base_url, "GET", "/api/doctor/install-state")[1].get("running"),
        15,
    )
    if not got:
        log.append("install: the server does not read it as running")
    made["install"] = "running"


# --------------------------------------------------------------------------- #
# Other computers: small fake MindFlocks on 127.0.0.1
# --------------------------------------------------------------------------- #
#: The fake devices' servers, kept so a test (or a second seed) can stop them.
_SERVERS: List[ThreadingHTTPServer] = []


def device_rows(rows: List[dict], device: str, plan: List[tuple]) -> List[dict]:
    """Rows for ``device``: each ``(title, template, task, extra)`` copies
    this computer's row ``template`` (its state is what the copy shows),
    renamed, with ``extra`` on top."""
    import copy

    by = {r.get("title"): r for r in rows}
    out = []
    now = time.time()
    for k, (title, template, task, extra) in enumerate(plan):
        src = by.get(template)
        if not src:
            continue
        r = copy.deepcopy(src)
        r.update(
            title=title,
            name="",
            parent="",
            spawned=False,
            task=task,
            task_headline=task,
            task_headline_prompt=task,
            last_prompt=task,
            last_prompt_full=task,
            flight=None,
            profile_id="",
            profile_effective="",
            profile_label="",
            sleeping=None,
            branch="feat/" + title,
            tmux_name="mindflock_" + title,
            activity_since=now - 60 * (k + 2),
        )
        for key in ("path", "folder"):
            if r.get(key):
                r[key] = "/Users/preview/%s/%s" % (device, title)
        r.update(extra)
        out.append(r)
    return out


def capabilities(name: str, spec: Dict[str, Any], sessions: int) -> Dict[str, Any]:
    """``GET /api/placement/capabilities`` of fake device ``name``."""
    return {
        "v": 1,
        "device": name,
        "host": name,
        "label": spec["label"],
        "os": {"system": spec["os"], "arch": "arm64"},
        "cpu": {"cores": 10},
        "ram_mb": spec["ram_mb"],
        "headroom": {
            "cpu": {"level": "ok", "util_pct": spec["cpu_pct"]},
            "memory": {"available_mb": spec["free_mb"], "level": spec["memory"]},
            "disk": device_disk(name, spec),
        },
        "power": {"battery": spec["battery"], "on_battery": spec["battery"]},
        "agents": [
            {"name": a, "installed": True, "signed_in": ok}
            for a, ok in spec["agents"].items()
        ],
        "sessions": {"total": sessions},
        "auto": "on",
        "at": int(time.time()),
    }


def serve_device(hello: dict, rows: List[dict], caps: dict) -> ThreadingHTTPServer:
    """One fake MindFlock on a free 127.0.0.1 port: hello, its sessions, its
    capability report and what runs by itself there (nothing: a 1.0
    MindFlock's empty list), read-only; anything else is a 404.

    It answers every read the other computer's pages make of a linked
    computer, so they agree that it is there: with no Running-by-itself
    list, that page said "mac-mini: didn't answer" while Settings said
    Connected and the phone listed its session as working (judge 8 daily,
    finding 4)."""
    bodies = {
        "/api/remote/hello": json.dumps(hello).encode(),
        "/api/instances": json.dumps(rows).encode(),
        "/api/placement/capabilities": json.dumps(caps).encode(),
        "/api/unattended/running": json.dumps(
            {"device": hello.get("device", ""), "rows": []}
        ).encode(),
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — http.server's name
            body = bodies.get(self.path.split("?", 1)[0])
            status = 200 if body is not None else 404
            body = body if body is not None else b'{"error": "not in the preview"}'
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):  # quiet
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    threading.Thread(
        target=srv.serve_forever, name="preview-device", daemon=True
    ).start()
    _SERVERS.append(srv)
    return srv


def tailnet_doc(me: str, devices: Dict[str, str]) -> Dict[str, Any]:
    """The ``tailscale status --json`` the server reads from the sandbox's
    ``no-tailnet.json``: this computer plus each fake device, reached at its
    own loopback port (``MindFlockPreviewURL``, backend/web/core/remote.py)."""
    peers = {}
    for k, (name, url) in enumerate(sorted(devices.items())):
        peers["nodekey:preview-%d" % k] = {
            "DNSName": name + ".preview.ts.net.",
            "HostName": name,
            "TailscaleIPs": ["100.64.0.%d" % (k + 2)],
            "Online": True,
            "OS": DEVICES.get(name, {}).get("os", "linux"),
            "MindFlockPreviewURL": url,
        }
    return {
        "BackendState": "Running",
        "Self": {
            "DNSName": me + ".preview.ts.net.",
            "HostName": me,
            "TailscaleIPs": ["100.64.0.1"],
            "Online": True,
            "OS": "macOS",
        },
        "Peer": peers,
    }


def other_computers(plans: Dict[str, List[tuple]]) -> Callable:
    """Stand up a fake MindFlock per device in ``plans`` (``{device:
    [(title, template, task, extra), ...]}``) and wait until this computer
    lists their sessions as ``<device>::<title>``."""

    def computers(sb: Sandbox, made: Dict[str, Any], repos, log: List[str]) -> None:
        rows = _rows(sb)
        status, mine = call(sb.base_url, "GET", "/api/remote/hello")
        mine = dict(mine) if isinstance(mine, dict) else {"app": "mindflock"}
        me = str(mine.get("device") or "preview-laptop")
        urls: Dict[str, str] = {}
        want = set()
        for name, plan in plans.items():
            spec = DEVICES[name]
            drows = device_rows(rows, name, plan)
            for r in drows:
                if isinstance(r.get("moved"), dict):  # it left THIS computer
                    r["moved"] = dict(r["moved"], at=time.time() - 18 * 60)
                    r["moved"]["from"] = me
            hello = dict(mine)
            hello.update(
                device=name,
                host=name,
                remote_control=True,
                auth=False,
                shared_link="",
                shared_link_live=None,
            )
            srv = serve_device(hello, drows, capabilities(name, spec, len(drows)))
            urls[name] = "http://127.0.0.1:%d" % srv.server_address[1]
            want |= {name + "::" + r["title"] for r in drows}
        (sb.scratch / "no-tailnet.json").write_text(json.dumps(tailnet_doc(me, urls)))
        seen: set = set()
        deadline = time.time() + 90
        while time.time() < deadline:
            call(sb.base_url, "POST", "/api/devices/refresh", {})
            seen = {r.get("title") for r in _rows(sb)} & want
            if seen == want:
                break
            time.sleep(2)
        if seen != want:
            log.append(
                "devices: %d of %d of their sessions listed" % (len(seen), len(want))
            )
        made["devices"] = {"computers": sorted(plans), "sessions": sorted(seen)}

    computers.__name__ = "other_computers"
    return computers


def _moved(title: str) -> Dict[str, Any]:
    """What a session moved for memory carries (SPEC §13.1): the computer it
    left (filled in when it is served), why, when, and the lineage id that
    keeps it the same session — the row fields ``lineage_id`` and ``moved``
    a real moved session has (session.instance.clean_moved; this computer's
    merged list adds ``moved.label``, "on mac-mini · moved for memory")."""
    return {
        "lineage_id": "lin-" + title,
        "moved": {"from": "", "reason": "memory", "at": 0},
    }


# --------------------------------------------------------------------------- #
# The scenarios
# --------------------------------------------------------------------------- #
#: v1-fleet: one session per state of SPEC §5.3, in its order.
V1_FLEET_STATES: Dict[str, str] = {
    "orchestrator": "working (a lead, on a route, switched to the Work account)",
    "billing-export": "asks you: a permission",
    "worker-schema": "asks you: a question with choices (a worker)",
    "release-notes": "ready to review (its report filed)",
    "search-index": "paused at your stop (Push)",
    "docs-refresh": "waits for you at a stop",
    "flaky-ci": "failed (a Command stop)",
    "db-migration": "agent closed (crashed)",
    "nightly-deps": "queued: an automatic start held back",
    "usage-report": "at its limit, waiting (Personal is out)",
    "api-docs": "asleep",
    "worker-api": "idle, your turn (a worker)",
    "theme-toggle": "landed (PR #312 merged)",
}

V1_SCENARIOS: Dict[str, Dict[str, Any]] = {
    "v1-fleet": {
        "summary": "13 sessions, one per state (SPEC §5.3): working, asks "
        "(permission, choice), review, paused, waits at a stop, failed, agent "
        "closed, queued, at its limit, asleep, idle, landed; a lead with two "
        "workers; four on routes; one moved to mac-mini; one switched to the "
        "Work account.",
        "sessions": [t for t in V1_FLEET_STATES if t != "nightly-deps"],
        "routes": ["lead-running", "halted", "waiting", "failed"],
        "reports": ["release-notes"],
        "gh_prs": True,
        # Paired with the one computer it stands up: a token for work-pc too
        # made Running by itself say "work-pc: offline" about a computer
        # no other page shows (judge 8 daily, finding 4).
        "prepare": _prepare(
            prepare_accounts, prepare_mac_mini_link, prepare_move_record
        ),
        "after": [
            switch_account("orchestrator", "work"),
            put_asleep("api-docs", "idle"),
            land("theme-toggle", 312),
            other_computers(
                {
                    "mac-mini": [
                        (
                            "docs-search",
                            "orchestrator",
                            "Make the docs searchable",
                            _moved("docs-search"),
                        )
                    ]
                }
            ),
            queue_start("nightly-deps", cap=True),
        ],
    },
    "approvals": {
        "summary": "Needs you with one request MindFlock held back of each kind: "
        "a project's setup, its check, its script, an install, an agent in a "
        "folder, a folder whose code may not be yours and a command.",
        "sessions": [
            "api-auth",
            "flaky-ci",
            "orchestrator",
            "worker-ui",
            "worker-api",
            "search-index",
        ],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "after": [seed_approvals],
    },
    "needs-you-7": {
        "summary": "Needs you with one card of every kind: review, permission, "
        "failed stop, paused, a stop to look over, a plan and a scheduled run "
        "that failed.",
        "sessions": [
            "release-notes",
            "billing-export",
            "flaky-ci",
            "search-index",
            "docs-refresh",
            "rate-limit-plan",
            "weekly-digest",
        ],
        "routes": ["failed", "halted", "waiting"],
        "reports": ["release-notes"],
        "after": [scheduled_failure("weekly-digest")],
    },
    "plan-card": {
        "summary": "Two plans waiting for your go: a short one with a "
        "heading, a list and code (rate-limit-plan) and one of 120 lines "
        "(billing-rewrite-plan).",
        "sessions": ["rate-limit-plan", "billing-rewrite-plan"],
        "routes": [],
    },
    "routes-running": {
        "summary": "Routes at work, seven sessions: a 2-stop and a 5-stop route "
        "running and one on the Push lane (Working); a failed Command stop, a "
        "stop paused before Push and an Open a PR lane whose agent asks "
        "(Needs you); one route finished (Finished today). Ship it, Ticket to "
        "merge and Docs review in the route picker. acme-api's page has two "
        "overrides: base branch develop and Default route Ship it.",
        "sessions": [
            "api-auth",
            "docs-refresh",
            "flaky-ci",
            "search-index",
            "billing-export",
            "orchestrator",
            "release-notes",
        ],
        "routes": ["two-stop", "five-stop", "failed", "halted", "finished"],
        "picker": True,
        "after": [
            on_lane("billing-export", "pr"),
            on_lane("orchestrator", "push"),
            # acme-api's page: its own base branch and Default route (T-068).
            project_overrides("acme-api", "develop", "Ship it"),
        ],
    },
    "first-run-install": {
        "summary": "The first run while the agent installs underneath: not "
        "onboarded, no agent on this computer yet, the install running.",
        "sessions": [],
        "routes": [],
        "onboarded": False,
        "agent": "missing",
        "after": [install_running],
    },
    "first-run-no-agent": {
        "summary": "The first run on a computer with no coding agent: not "
        "onboarded, none installed, nothing running.",
        "sessions": [],
        "routes": [],
        "onboarded": False,
        "agent": "missing",
    },
    "first-run-signed-out": {
        "summary": "The first run with Claude Code installed but not signed in.",
        "sessions": [],
        "routes": [],
        "onboarded": False,
        "agent": "signed-out",
    },
    "accounts-pool": {
        "summary": "Three Claude accounts (Personal, Work, Spare); Personal is "
        "out: one session waits for its reset, one was switched to Work.",
        "sessions": ["api-auth", "usage-report", "search-index"],
        "routes": [],
        "prepare": prepare_accounts,
        "after": [
            switch_account("api-auth", "work"),
            switch_account("search-index", "spare"),
        ],
    },
    "accounts-one": {
        "summary": "One Claude account in rotation (Personal, 41 %); the "
        "agent's own login is left out (on macOS the server always counts it).",
        "sessions": ["api-auth", "usage-report"],
        "routes": [],
        "prepare": prepare_one_account,
    },
    "accounts-switched": {
        "summary": "Three Claude accounts; Personal hit its limit a moment ago "
        "and four sessions continued on Work: the Usage pill flashes ⇄ Work, "
        "Today lists it, each tile's chip says so.",
        "sessions": ["api-auth", "flaky-ci", "search-index", "docs-refresh"],
        "routes": [],
        "prepare": prepare_accounts,
        "after": [
            switch_account("api-auth", "work"),
            switch_account("flaky-ci", "work"),
            switch_account("search-index", "work"),
            switch_account("docs-refresh", "work"),
            switched_just_now(("api-auth", "flaky-ci", "search-index", "docs-refresh")),
        ],
    },
    "accounts-all-out": {
        "summary": "Every Claude account at its limit (Personal back first, in "
        "2 h): the calm banner above the sessions, naming them and the reset.",
        "sessions": ["api-auth", "flaky-ci", "search-index"],
        "routes": [],
        "prepare": prepare_all_out,
    },
    "memory-tight": {
        "summary": "This computer short on memory (22.4 of 25.4 GB, a fake "
        "reading): two idle sessions asleep for memory, an automatic start "
        "held back, and two linked computers (mac-mini fine, work-pc tight "
        "and on battery).",
        "sessions": [
            "api-auth",
            "billing-export",
            "search-index",
            "release-notes",
            "flaky-ci",
        ],
        "routes": [],
        "env": {
            "MINDFLOCK_MEMORY_GUARD": "1",
            "MINDFLOCK_MEMORY_PROC_ROOT": "{scratch}/fakeproc",
        },
        "create": {"start_anyway": True},
        "prepare": prepare_memory_tight,
        "after": [
            put_asleep("search-index", "memory"),
            put_asleep("release-notes", "memory"),
            other_computers(
                {
                    "mac-mini": [
                        ("ios-push", "api-auth", "Add push to the iOS app", {})
                    ],
                    "work-pc": [
                        ("nightly-backup", "flaky-ci", "Check last night's backup", {})
                    ],
                }
            ),
            queue_start("nightly-deps", cap=False),
        ],
    },
    "updater-0.24": {
        "summary": "Someone updating from 0.24: their settings file (light "
        "Heron with the Oriole accent, every sidebar Tools bar on, their own "
        "keys, 'Goes as far as: commit and push', 0.24's What's new seen) and "
        "three sessions. Shoot with --theme own to keep their look; the "
        "first launch shows What moved (--click 'text=Got it' to see under it).",
        "sessions": ["api-auth", "billing-export", "docs-refresh"],
        "updating": True,
        "routes": [],
        "prepare": prepare_0_24,
    },
}


#: How long the person in ``v1-after-lunch`` has been away.
LUNCH_S = 3 * 3600


def prepare_after_lunch(sb: Sandbox) -> None:
    """The person's last input three hours ago (``away.json``,
    core.away): everything the scenario makes after it came in while they
    were away, so the first page they open is the one a person back from
    lunch sees (While you were away)."""
    (sb.mf_home / "away.json").write_text(
        json.dumps({"last_input": time.time() - LUNCH_S, "absence": None, "landed": []})
    )


V1_SCENARIOS["v1-after-lunch"] = dict(
    V1_SCENARIOS["v1-fleet"],
    summary="v1-fleet, seen by someone back from lunch: their last input "
    "three hours ago, so everything in it came in while they were away.",
    prepare=_prepare(
        prepare_accounts,
        prepare_mac_mini_link,
        prepare_move_record,
        prepare_after_lunch,
    ),
)

SESSIONS.update(V1_SESSIONS)
ROUTES.update(V1_ROUTES)
SCENARIOS.update(V1_SCENARIOS)
