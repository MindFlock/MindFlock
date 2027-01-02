"""The round-8 fleet: one sealed scratch MindFlock with sixteen sessions.

Built on the preview sandbox (``scripts/mfpreview``): its own home, its own
tmux socket, a spare port, the stub ``claude`` that plays a screen per session
(working, a permission prompt, a question, a crash, idle with a commit), and
every machine-wide tool (``tailscale``, ``systemctl``…) replaced by a stub that
fails. On top of that this module adds what the round-8 rules need:

* two projects, ``acme-api`` and ``acme-web``, each with a bare ``origin`` in
  the scratch dir, so a check card's Yes reaches "commit, push, open PR";
* a stand-in ``gh`` that is signed in, opens a PR on ``gh pr create`` (it
  records it and prints its URL) and answers ``gh pr list`` / ``gh pr view``
  from that record; every call is logged to ``gh-calls.log``;
* ``away.json`` saying the person's last input was an hour ago, so the server
  is in an absence when the sessions start and "While you were away" has
  something to count;
* the agent cap raised past the fleet, so no session waits for a slot.

The sessions start in parallel (a launch is a tmux session and a worktree;
one at a time costs about a minute and a half for sixteen). Their states:

==================  ==========  ==================================================
session             project     what it is doing
==================  ==========  ==================================================
billing-export      acme-api    asks permission: ``uv add redis``
pdf-receipts        acme-api    asks permission: ``rm -rf build/receipts``
worker-schema       acme-web    a worker of orchestrator; asks a question (3 answers)
search-index        acme-api    on a route, paused before Push
db-migration        acme-api    its agent crashed
flaky-ci            acme-web    on a route whose test stop failed
csv-export          acme-api    finished; one of its claims failed (a careful card)
csv-polish          acme-api    finished, clean
release-notes       acme-web    finished, clean
docs-refresh        acme-web    finished, clean
theme-toggle        acme-web    finished; changed ``src/theme.css``
dark-mode           acme-web    finished; changed ``src/theme.css`` too (overlap)
api-auth            acme-api    working, on no route
orchestrator        acme-web    a lead, working
worker-ui           acme-web    a worker of orchestrator, working
worker-api          acme-web    a worker of orchestrator, idle
==================  ==========  ==================================================

``python -m tests.e2e.round8._fleet`` boots one, prints its URL and holds it
until Ctrl+C (for looking at it by hand).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from mfpreview import scenarios as _sc  # noqa: E402
from mfpreview.sandbox import Sandbox, call  # noqa: E402

#: The projects: name -> commits on main (message, {path: text}).
REPOS: Dict[str, List[tuple]] = {
    "acme-api": [
        (
            "Initial API",
            {
                "README.md": "# acme-api\n",
                "app/__init__.py": "",
                "app/billing.py": "def invoices(account):\n    return []\n",
            },
        )
    ],
    "acme-web": [
        (
            "Initial web",
            {
                "README.md": "# acme-web\n",
                "src/App.tsx": "export const App = () => null;\n",
                "src/theme.css": ":root { color: black; }\n",
                "CHANGELOG.md": "# Changelog\n",
                "docs/getting-started.md": "# Getting started\n",
            },
        )
    ],
}

#: The sessions: title -> {repo, prompt, role (the stub's screen), parent?,
#: report? (a report_result filed once it has committed)}.
FLEET: Dict[str, Dict[str, Any]] = {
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
    "search-index": {
        "repo": "acme-api",
        "prompt": "Rebuild the search index nightly",
        "role": {
            "screen": "idle",
            "lines": ["Added a nightly reindex task."],
            "files": {"app/reindex.py": "def reindex():\n    ...\n"},
            "commit": "Nightly search reindex",
        },
    },
    "db-migration": {
        "repo": "acme-api",
        "prompt": "Migrate the invoices table to the new schema",
        "role": {"screen": "crash"},
    },
    "flaky-ci": {
        "repo": "acme-web",
        "prompt": "Find out why the dashboard test is flaky",
        "role": {
            "screen": "idle",
            "lines": ["The test races the clock; a fix is started."],
            "files": {"src/clock.ts": "export const now = () => Date.now();\n"},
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
        "report": {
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
        "report": {
            "summary": "Every CSV field is quoted, so a comma in a name stays in its column.",
            "claims": [
                {
                    "text": "A name with a comma stays in one column",
                    "evidence": {"result": "pass"},
                }
            ],
            "how_to_check": [{"text": "Export Smith, John", "expect": "one column"}],
        },
    },
    "release-notes": {
        "repo": "acme-web",
        "prompt": "Draft the 1.4 release notes",
        "role": {
            "screen": "idle",
            "lines": ["Drafted CHANGELOG.md for 1.4.0."],
            "files": {"CHANGELOG.md": "# Changelog\n\n## 1.4.0\n\n- CSV export\n"},
            "commit": "Release notes for 1.4.0",
        },
        "report": {
            "summary": "Drafted the 1.4.0 release notes from the merged work.",
            "claims": [
                {
                    "text": "CHANGELOG.md has a 1.4.0 section",
                    "evidence": {"result": "pass"},
                }
            ],
            "how_to_check": [
                {"text": "Read CHANGELOG.md", "expect": "a 1.4.0 section"}
            ],
        },
    },
    "docs-refresh": {
        "repo": "acme-web",
        "prompt": "Rewrite the getting-started guide",
        "role": {
            "screen": "idle",
            "lines": ["Rewrote docs/getting-started.md."],
            "files": {
                "docs/getting-started.md": "# Getting started\n\n1. npm ci\n2. npm start\n"
            },
            "commit": "Rewrite the getting-started guide",
        },
        "report": {
            "summary": "Rewrote the getting-started guide with install and run steps.",
            "claims": [
                {
                    "text": "The guide lists npm ci then npm start",
                    "evidence": {"result": "pass"},
                }
            ],
            "how_to_check": [{"text": "Follow the guide", "expect": "the app starts"}],
        },
    },
    "theme-toggle": {
        "repo": "acme-web",
        "prompt": "Add a dark/light toggle to the dashboard",
        "role": {
            "screen": "idle",
            "lines": ["Added the toggle and its colours."],
            "files": {
                "src/Theme.tsx": "export const Theme = () => null;\n",
                "src/theme.css": ":root { color-scheme: light dark; }\n",
            },
            "commit": "Theme toggle",
        },
        "report": {
            "summary": "Added a dark/light toggle to the dashboard header.",
            "claims": [
                {
                    "text": "The toggle sits in the header",
                    "evidence": {"result": "pass"},
                }
            ],
            "how_to_check": [{"text": "Flip it", "expect": "the colours change"}],
        },
    },
    "dark-mode": {
        "repo": "acme-web",
        "prompt": "Add a dark theme to the dashboard",
        "role": {
            "screen": "idle",
            "lines": ["Added a dark theme."],
            "files": {"src/theme.css": ":root { background: #111; }\n"},
            "commit": "Dark theme",
        },
        "report": {
            "summary": "Added a dark theme to the dashboard.",
            "claims": [
                {"text": "The page is dark at night", "evidence": {"result": "pass"}}
            ],
            "how_to_check": [{"text": "Open it at night", "expect": "dark"}],
        },
    },
    "api-auth": {
        "repo": "acme-api",
        "prompt": "Add a password reset flow to the auth API",
        "role": {
            "screen": "working",
            "lines": ["I'll add a reset token model and two endpoints."],
        },
    },
    "orchestrator": {
        "repo": "acme-web",
        "prompt": "Ship the new dashboard: split it across workers",
        "role": {
            "screen": "working",
            "lines": ["Split into three workers; waiting for their reports."],
        },
    },
    "worker-ui": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Build the dashboard cards",
        "role": {"screen": "working", "lines": ["Building src/Cards.tsx"]},
    },
    "worker-schema": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Pick the storage for the dashboard stats",
        "role": {
            "screen": "choose",
            "choose": {
                "header": "Database",
                "question": "Which database should the dashboard stats use?",
                "options": [
                    ["Postgres", "what the API uses"],
                    ["SQLite", "one file"],
                    ["Redis", "fast, not durable"],
                ],
            },
        },
    },
    "worker-api": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Add the dashboard stats endpoint client",
        "role": {"screen": "idle", "lines": ["Wrote the client stub."]},
    },
}

#: The routes: key -> (session, the preview's route spec it borrows).
ROUTES = {"halted": "search-index", "failed": "flaky-ci"}

#: The finished sessions the timed walk carries to a PR, and the burst.
WALK_SHIP = ("csv-polish", "release-notes", "docs-refresh")
WALK_BURST = (
    "Show the build number in the footer",
    "Add a loading spinner to the dashboard",
    "Fix the typo on the pricing page",
)

#: The stand-in ``gh``: signed in; ``pr create`` records a PR and prints its
#: URL; ``pr list --head`` / ``pr view`` answer from the record; everything
#: else fails. Every call is appended to ``gh-calls.log``.
GH_STUB = r"""#!{python}
import json, os, sys, time
a = sys.argv[1:]
LOG = {log!r}
PRS = {prs!r}
with open(LOG, "a") as f:
    f.write(json.dumps({"argv": a, "cwd": os.getcwd(), "t": time.time()}) + "\n")
def load():
    try:
        return json.load(open(PRS))
    except (OSError, ValueError):
        return {}
def opt(name):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else ""
if a[:2] == ["auth", "status"]:
    print("Logged in to github.com as stand-in")
    sys.exit(0)
if a[:1] == ["--version"]:
    print("gh version 2.60.0 (stand-in)")
    sys.exit(0)
if a[:2] == ["pr", "create"]:
    prs = load()
    head, base = opt("--head"), opt("--base")
    n = 400 + sum(len(v) for v in prs.values()) + 1
    pr = {"number": n, "url": "https://github.com/acme/stand-in/pull/%d" % n,
          "state": "OPEN", "headRefName": head, "baseRefName": base,
          "title": opt("--title") or head, "isDraft": False, "mergeable": "MERGEABLE",
          "statusCheckRollup": [], "reviewDecision": ""}
    prs.setdefault(head, []).append(pr)
    json.dump(prs, open(PRS, "w"))
    print(pr["url"])
    sys.exit(0)
if a[:2] == ["pr", "list"]:
    print(json.dumps(load().get(opt("--head"), [])))
    sys.exit(0)
if a[:2] == ["pr", "view"]:
    branch = a[2] if len(a) > 2 and not a[2].startswith("-") else ""
    got = load().get(branch) or []
    if not got:
        sys.stderr.write("no pull requests found for branch %s\n" % branch)
        sys.exit(1)
    print(json.dumps(got[-1]))
    sys.exit(0)
sys.stderr.write("gh stand-in: not handled\n")
sys.exit(1)
"""


class FleetSandbox(Sandbox):
    """The preview sandbox plus the fleet's own files, laid out before the
    server first reads them."""

    def lay_out(self) -> None:
        super().lay_out()
        # An absence in progress: the last input was an hour ago (the server
        # reads this file once, at its first look, so it must exist first).
        (self.mf_home / "away.json").write_text(
            json.dumps(
                {"last_input": time.time() - 3600, "absence": None, "landed": []}
            )
        )
        # A new 1.0 install, not an update from 0.24: the preview's settings
        # file holds more than the install wizard writes, which the server
        # reads as "used before" and so keeps 0.24's reach on check cards
        # ("mark it reviewed"). A new install's record says "new", so each
        # project's rule is the default, "commit, push, open PR".
        (self.mf_home / "carry.json").write_text(
            json.dumps(
                {"seed": "new", "seed_at": time.time(), "rules": {}, "cards": {}}
            )
        )
        settings = json.loads(self.settings_path.read_text())
        settings.setdefault("general", {})["max_live_agents"] = 40
        self.settings_path.write_text(json.dumps(settings, indent=2))
        gh = self.bin_dir / "gh"
        gh.write_text(
            GH_STUB.replace("{python}", sys.executable)
            .replace("{log!r}", repr(str(self.gh_log)))
            .replace("{prs!r}", repr(str(self.scratch / "gh-prs.json")))
        )
        gh.chmod(0o755)

    def stop(self):  # noqa: D401 — the sandbox's stop, then its run dir
        try:
            return super().stop()
        finally:
            import shutil

            shutil.rmtree(self.run_dir, ignore_errors=True)

    @property
    def gh_log(self) -> Path:
        return self.scratch / "gh-calls.log"

    def gh_calls(self) -> List[dict]:
        try:
            lines = self.gh_log.read_text().splitlines()
        except OSError:
            return []
        return [json.loads(x) for x in lines if x.strip()]

    def prs(self) -> Dict[str, list]:
        try:
            return json.loads((self.scratch / "gh-prs.json").read_text())
        except (OSError, ValueError):
            return {}

    # -- tiny HTTP helpers ---------------------------------------------------
    def get(self, path: str) -> Any:
        status, body = call(self.base_url, "GET", path)
        assert status < 400, (path, status, body)
        return body

    def post(self, path: str, body: Optional[dict] = None) -> tuple:
        return call(self.base_url, "POST", path, body or {})

    def put(self, path: str, body: Optional[dict] = None) -> tuple:
        return call(self.base_url, "PUT", path, body or {})

    def rows(self) -> List[dict]:
        body = self.get("/api/instances")
        return body if isinstance(body, list) else list(body.get("instances") or [])

    def row(self, title: str) -> Optional[dict]:
        return next((r for r in self.rows() if r.get("title") == title), None)

    def decisions(self) -> dict:
        return self.get("/api/decisions")

    #: How long a session's sends must stay settled to count as settled: a
    #: sentence typed into a stub that never shows it in its box is kept as
    #: unconfirmed a few seconds after the router says sent (a "Did your
    #: message arrive?" card), and let go about five seconds later, when
    #: the stub is seen working after it.
    SETTLED_FOR_S = 10.0

    def in_flight(self, titles: Optional[List[str]] = None) -> List[str]:
        """The sessions (of ``titles``, else all) with a send not settled: a
        sentence MindFlock could not confirm arrived (core.send_outcome:
        ``unconfirmed``, ``unsure``, ``kept``), the one that raises a card.
        A prompt queued for a working stub is not: it waits there for good
        (the stub never stops working) and raises no card."""
        out = []
        for r in self.rows():
            if titles is not None and r["title"] not in titles:
                continue
            q = r.get("queue") if isinstance(r.get("queue"), dict) else {}
            if any(q.get(k) for k in ("unconfirmed", "unsure", "kept")):
                out.append(r["title"])
        return out

    def settle_sends(
        self, titles: Optional[List[str]] = None, timeout: float = 90.0
    ) -> None:
        """Wait until the sends to ``titles`` (else every session) have
        settled and stayed so for :data:`SETTLED_FOR_S`: a test that sends
        leaves no card coming and going for the tests after it, and a test
        that counts cards starts from a list that holds still."""
        deadline = time.time() + timeout
        quiet_since = None
        while True:
            busy = self.in_flight(titles)
            now = time.time()
            if busy:
                quiet_since = None
            elif quiet_since is None:
                quiet_since = now
            elif now - quiet_since >= self.SETTLED_FOR_S:
                return
            if now > deadline:
                raise AssertionError("sends never settled: %s" % busy)
            time.sleep(0.5)

    def set_screen(self, title: str, screen: str) -> None:
        """What the stub for ``title`` plays from its next look (every 2 s)."""
        roles = json.loads(self.roles_path.read_text())
        roles.setdefault(title, {})["screen"] = screen
        self.set_roles(roles)


def wait_for(
    pred: Callable[[], Any], timeout: float, step: float = 0.3, what: str = ""
) -> Any:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = pred()
        if last:
            return last
        time.sleep(step)
    raise AssertionError(
        "timed out after %ss waiting for %s (last: %r)" % (timeout, what, last)
    )


def shape(sb: FleetSandbox) -> tuple:
    """The one list as (count, parts, sorted (band, kind, session) per card)."""
    d = sb.decisions()
    return (
        d.get("count"),
        d.get("parts"),
        tuple(
            sorted(
                (
                    c.get("band"),
                    c.get("kind"),
                    (c.get("session") or {}).get("title") or "",
                )
                for c in d.get("cards") or []
            )
        ),
    )


def settle(sb: FleetSandbox, quiet: float = 2.0, timeout: float = 30.0) -> tuple:
    """Wait until the one list has not changed for ``quiet`` seconds."""
    deadline = time.time() + timeout
    last, since = shape(sb), time.time()
    while time.time() < deadline:
        time.sleep(0.5)
        now = shape(sb)
        if now != last:
            last, since = now, time.time()
        elif time.time() - since >= quiet:
            return now
    raise AssertionError("the one list kept changing for %ss: %r" % (timeout, last))


class Timeline:
    """Reads ``/api/decisions`` once a second in the background and keeps
    every change: the evidence when the count or its parts move by
    themselves."""

    def __init__(self, sb: FleetSandbox) -> None:
        import threading

        self.sb = sb
        self.changes: List[dict] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self) -> None:
        last = None
        while not self._stop.wait(1.0):
            try:
                count, parts, cards = shape(self.sb)
            except Exception:  # noqa: BLE001 — the server is going away
                continue
            if (count, parts, cards) != last:
                self.changes.append(
                    {
                        "t": round(time.time(), 1),
                        "count": count,
                        "parts": parts,
                        "cards": cards,
                    }
                )
                last = (count, parts, cards)

    def stop(self) -> List[dict]:
        self._stop.set()
        self._t.join(timeout=3)
        return self.changes


def _make_repos(sb: FleetSandbox) -> Dict[str, str]:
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
        bare = sb.repos_dir / (name + ".git")
        sb.git(sb.repos_dir, "init", "-q", "--bare", str(bare))
        sb.git(repo, "remote", "add", "origin", str(bare))
        sb.git(repo, "push", "-q", "-u", "origin", "main")
        paths[name] = str(repo)
    return paths


def _create(sb: FleetSandbox, title: str, repos: Dict[str, str]) -> Optional[str]:
    spec = FLEET[title]
    body = {"title": title, "repo_path": repos[spec["repo"]], "prompt": spec["prompt"]}
    if spec.get("parent"):
        body["parent"] = spec["parent"]
    status, resp = sb.post("/api/instances", body)
    if status >= 400:
        return "session %s: create refused %s %s" % (title, status, resp)
    try:
        wait_for(
            lambda: (sb.row(title) or {}).get("status") not in (None, "", "loading"),
            90,
            0.5,
            "%s to start" % title,
        )
    except AssertionError as err:
        return str(err)
    return None


#: How long the stub may take to commit before its report is filed: two
#: fleets on one machine (pytest -n 2) took past the old flat 60 s.
COMMIT_CEILING_S = 240


def _committed(sb: FleetSandbox, title: str) -> bool:
    """The session's own commit is on its branch (its worktree is past
    main): the card the report files needs it."""
    folder = str((sb.row(title) or {}).get("folder") or "")
    if not folder or not os.path.isdir(folder):
        return False
    try:
        return (
            int(sb.git(Path(folder), "rev-list", "--count", "main..HEAD").strip() or 0)
            > 0
        )
    except Exception:  # noqa: BLE001 — not yet a repo, or git busy: not yet
        return False


def _file_report(sb: FleetSandbox, title: str) -> Optional[str]:
    rep = dict(FLEET[title]["report"], session=title, status="done")

    def filed():
        status, body = sb.post("/api/todo/review/report", rep)
        return status < 400 and (body or {}).get("kind") == "card"

    try:
        # The card files only once the server sees the stub's commit: wait
        # on the commit itself (generous ceiling), then on the card.
        wait_for(
            lambda: _committed(sb, title), COMMIT_CEILING_S, 1.0, "%s's commit" % title
        )
        wait_for(filed, 60, 1.0, "a check card for %s" % title)
    except AssertionError as err:
        return str(err)
    return None


def seed(sb: FleetSandbox) -> Dict[str, Any]:
    """Start the fleet; returns ``{"problems": [...], "seconds": {...}}``."""
    t0 = time.time()
    problems: List[str] = []
    repos = _make_repos(sb)
    sb.set_roles({t: dict(s["role"], prompt=s["prompt"]) for t, s in FLEET.items()})
    # Prefs a person who has used the app has: no tour, no tips, What's new
    # seen (the preview's shots set the same).
    from mfpreview.shots import seen_floor

    version = str((sb.get("/api/remote/hello") or {}).get("version") or "")
    prefs: Dict[str, Any] = {"welcome_tour": True, "hints": False}
    if version:
        prefs["whats_new_seen"] = seen_floor(version)
    sb.post("/api/prefs", prefs)
    leads = [t for t, s in FLEET.items() if not s.get("parent")]
    workers = [t for t, s in FLEET.items() if s.get("parent")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        problems += [p for p in pool.map(lambda t: _create(sb, t, repos), leads) if p]
        problems += [p for p in pool.map(lambda t: _create(sb, t, repos), workers) if p]
    t_sessions = time.time() - t0
    flights = {}
    for key, title in ROUTES.items():
        spec = dict(_sc.ROUTES[key], session=title)
        _sc.ROUTES.setdefault("r8-" + key, spec)
        fid = _sc.start_route(sb, "r8-" + key, problems)
        if fid:
            flights[key] = fid
    reported = [t for t, s in FLEET.items() if s.get("report")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        problems += [p for p in pool.map(lambda t: _file_report(sb, t), reported) if p]
    _sc.seed_schedule(sb, repos, problems)
    status, body = sb.post(
        "/api/ideas",
        {"text": "Try a GraphQL layer over the API", "repo": repos["acme-api"]},
    )
    if status >= 400:
        problems.append("idea refused %s %s" % (status, body))
    for key, fid in flights.items():
        want = _sc.ROUTES[key]["want"]
        try:
            wait_for(
                lambda: _sc._flight(sb, fid).get("state") in want,
                60,
                0.5,
                "route " + key,
            )
        except AssertionError as err:
            problems.append(str(err))
    # Every session's card is in (an ask is read off its screen, a crash off
    # its pane): wait until the one list has settled on its blocked asks.
    asks = {"billing-export", "pdf-receipts", "worker-schema"}
    try:
        wait_for(
            lambda: asks
            <= {
                (c.get("session") or {}).get("title")
                for c in sb.decisions().get("cards", [])
            },
            60,
            0.5,
            "the three asks in Needs you",
        )
    except AssertionError as err:
        problems.append(str(err))
    try:
        settle(sb, 3.0, 45)
    except AssertionError as err:
        problems.append(str(err))
    return {
        "problems": problems,
        "repos": repos,
        "seconds": {
            "sessions": round(t_sessions, 1),
            "total": round(time.time() - t0, 1),
        },
    }


#: Watches the process that booted the fleet (pytest, or this module by
#: hand). When that process is gone (killed, even by SIGKILL, which no
#: teardown sees) it stops the server's process group and its tmux server
#: and removes the scratch folders. macOS has no "die with your parent" (the
#: sandbox's prctl is Linux only): without this a killed run leaves a server,
#: its tmux and its stub agents running.
_WATCHDOG = r"""
import os, shutil, signal, subprocess, sys, time
owner, server, tmux, sock = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
def alive(p):
    try:
        os.kill(p, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
while alive(server):
    if not alive(owner):
        try:
            os.killpg(server, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(50):
            if not alive(server):
                break
            time.sleep(0.2)
        else:
            try:
                os.killpg(server, signal.SIGKILL)
            except OSError:
                pass
        if os.path.exists(sock):
            subprocess.run([tmux, "-S", sock, "kill-server"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10, check=False)
        for d in sys.argv[5:]:
            shutil.rmtree(d, ignore_errors=True)
        break
    time.sleep(1)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _tagged(preview_id: str) -> List[int]:
    """This user's processes whose environment carries the preview's id."""
    from mfpreview.sandbox import preview_pids

    return preview_pids(preview_id)


def leftovers(sb: FleetSandbox, clean: bool = True) -> List[str]:
    """What the fleet left after its stop: the server, a process tagged with
    its id, its tmux server, its folders. With ``clean`` each is removed as
    it is found; the list says what was there."""
    import shutil
    import signal
    import subprocess

    left = []
    pid = getattr(sb, "server_pid", 0)
    if pid and _alive(pid):
        left.append("server %d" % pid)
        if clean:
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
    for p in _tagged(sb.id):
        left.append("process %d (MFPREVIEW_ID=%s)" % (p, sb.id))
        if clean:
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
    sock = sb.tmux_socket
    if sock.exists():
        left.append("tmux socket %s" % sock)
        if clean:
            subprocess.run(
                [sb.real_tmux, "-S", str(sock), "kill-server"],
                capture_output=True,
                timeout=10,
                check=False,
            )
    for d in (sb.scratch, sb.run_dir):
        if d and Path(d).exists():
            left.append("folder %s" % d)
            if clean:
                shutil.rmtree(d, ignore_errors=True)
    return left


def boot(scratch_parent: Optional[str] = None) -> FleetSandbox:
    """Boot the fleet's server, with a watchdog that stops it if this
    process dies without its teardown."""
    import subprocess

    parent = scratch_parent or tempfile.gettempdir()
    run_dir = Path(tempfile.mkdtemp(prefix="mfr8-run-", dir=parent))
    sb = FleetSandbox(scenario="round-8", scratch_parent=parent, run_dir=run_dir)
    sb.start(timeout=90)
    sb.server_pid = sb.proc.pid
    sb.watchdog = subprocess.Popen(
        [
            sys.executable,
            "-c",
            _WATCHDOG,
            str(os.getpid()),
            str(sb.proc.pid),
            sb.real_tmux,
            str(sb.tmux_socket),
            str(sb.scratch),
            str(run_dir),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return sb


if __name__ == "__main__":  # pragma: no cover — by hand only
    import signal

    def _term(*_):
        raise KeyboardInterrupt

    # `kill <pid>` stops it as Ctrl+C does: through its teardown.
    signal.signal(signal.SIGTERM, _term)
    sb = boot(os.environ.get("MFR8_SCRATCH"))
    print("pid %d (kill it, never by a name pattern)" % os.getpid(), flush=True)
    try:
        t = time.time()
        made = seed(sb)
        print(
            json.dumps(
                {"url": sb.base_url, "scratch": str(sb.scratch), **made}, indent=1
            )
        )
        print("booted+seeded in %.1fs; Ctrl+C stops it" % (time.time() - t), flush=True)
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    finally:
        sb.stop()
