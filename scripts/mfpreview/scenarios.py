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

import time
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
            "files": {"app/billing.py": "def invoices(account):\n    return account.open_invoices\n"},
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
            {"text": "No query reads the dropped columns", "evidence": {"result": "pass"}},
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
            {"text": "GET /invoices.csv returns every invoice", "evidence": {"result": "pass"}},
            {"text": "Amounts keep two decimals", "evidence": {"result": "fail"}},
        ],
        "how_to_check": [{"text": "Export a big account", "expect": "a file within seconds"}],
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
        "card's Edit for the \"When … starts\" dialog.",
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
        {"name": "Nightly test sweep", "program": "claude", "repo_path": api,
         "prompt": "Run the full test suite and fix anything flaky.",
         "schedule": {"at": "21:00", "days": "weekdays"}},
        {"name": "Update dependencies", "program": "", "repo_path": api,
         "prompt": "Bump outdated dependencies and run the tests.",
         "schedule": {"cron": "0 7 * * 1", "spread": True}},
        {"name": "Triage helper", "program": "claude", "repo_path": api,
         "prompt": "Read the new issues and label them."},
    ]
    one = [{"kind": "agent", "title": "Do the work", "config": {"prompt": "Tidy up"}}]
    plans = [
        {"name": "Weekly cleanup", "steps": one,
         "trigger": {"kind": "schedule", "schedule": {"at": "09:00", "days": "weekdays"}},
         "session": {"repo_path": api, "program": "claude", "model": ""}},
        {"name": "Deploy on alert", "steps": one,
         "trigger": {"kind": "hook", "quiet_minutes": 30},
         "session": {"repo_path": api, "program": "claude", "model": ""}},
        {"name": "Fix red main", "steps": one,
         "trigger": {"kind": "main_red", "repo": api},
         "session": {"repo_path": api, "program": "", "model": ""}},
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
            "config": {"command": "echo 'FAIL src/App.test.tsx'; echo '2 failed, 41 passed'; exit 1"},
        },
        {"kind": "you", "title": "Check the fix", "config": {"text": "Re-run CI"}},
    ]
    status, body = call(
        sb.base_url, "POST", "/api/flights/plans", {"name": "Weekly blog post", "steps": failing}
    )
    plan_id = ((body or {}).get("plan") or {}).get("id") if isinstance(body, dict) else None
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
            "session": {"repo_path": repos["acme-api"], "program": "claude", "model": ""},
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
    return made
