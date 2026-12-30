"""An invented fleet and prompts typed the way the owner types, for the
router's scorer (scripts/qa/router_replay.py --public, tests/unit/
test_session_topics.py).

14 sessions on 3 computers (this one, mac-mini, rig), three projects
(acme-api, acme-web, ml-pipeline). Each session carries what the server
knows of it: its row (title, branch, task line, the tail of its last reply,
its state) and its record (core.session_topics: the person's own prompts to
it, the files it changed or read, its PR, its to-dos).

Each case: ``text``, ``here`` (the session in focus: the one typed in last),
``truth`` (the row title it belongs in, "" for a new session) and ``kind``
(``follow``: the session in focus; ``back``: one from earlier; ``new``).

HELD_OUT was written before the scorer changed and is never tuned on; DEV is
what the scorer was tuned on.
"""

from __future__ import annotations

from typing import List

#: 29 Dec 2026, 10:00 UTC.
NOW = 1798538400.0
MIN = 60.0
H = 3600.0
D = 86400.0

ROOTS = {
    "acme-api": "/home/me/code/acme-api",
    "acme-web": "/home/me/code/acme-web",
    "ml-pipeline": "/home/me/code/ml-pipeline",
}

# Each session: name, computer ("" = this one), repo, branch, state, the
# task line, the tail of the last reply, and its record: prompts (minutes
# ago, words), files ((op, path, minutes ago)), pr.
FLEET = [
    {
        "name": "csv-export",
        "computer": "",
        "repo": "acme-api",
        "branch": "feat/invoice-export",
        "state": "idle",
        "headline": "Export invoices",
        "since": 18 * MIN,
        "reply": "Done: the export now streams rows instead of loading all invoices first.",
        "prompts": [
            (300, "export invoices for an account as a csv download"),
            (90, "stream it, big accounts time out"),
            (
                20,
                "the csv header is in the wrong order, customer_id should be the first column",
            ),
        ],
        "files": [
            ("edit", "src/export/invoices_csv.py", 20),
            ("edit", "tests/test_invoice_export.py", 60),
            ("read", "src/models/invoice.py", 200),
        ],
        "pr": {"number": 41, "title": "Invoice export as CSV"},
    },
    {
        "name": "login-fix",
        "computer": "",
        "repo": "acme-web",
        "branch": "fix/login-redirect",
        "state": "working",
        "headline": "Fix the login redirect",
        "since": 2 * MIN,
        "reply": "Looking at the session cookie: it is set after the redirect fires.",
        "prompts": [
            (120, "after login it redirects back to /login forever on safari"),
            (15, "check the session cookie samesite setting"),
        ],
        "files": [
            ("edit", "src/auth/LoginForm.tsx", 10),
            ("edit", "src/auth/session.ts", 12),
        ],
    },
    {
        "name": "dark-mode",
        "computer": "",
        "repo": "acme-web",
        "branch": "feat/theme-toggle",
        "state": "idle",
        "headline": "Add a theme toggle",
        "since": 50 * MIN,
        "reply": "The toggle now switches between light and dark and follows the system setting.",
        "prompts": [
            (240, "add a light/dark theme toggle in settings"),
            (55, "follow the system setting by default"),
        ],
        "files": [
            ("edit", "src/theme/ThemeToggle.tsx", 55),
            ("edit", "src/styles/tokens.css", 60),
        ],
    },
    {
        "name": "rate-limit",
        "computer": "",
        "repo": "acme-api",
        "branch": "feat/limiter",
        "state": "asleep",
        "headline": "Rate limit the public endpoints",
        "since": 26 * H,
        "reply": "Added a token bucket per API key, 60 requests a minute.",
        "prompts": [(28 * 60, "rate limit the public endpoints per api key, 60/min")],
        "files": [
            ("edit", "src/middleware/limiter.py", 27 * 60),
            ("edit", "tests/test_limiter.py", 27 * 60),
        ],
    },
    {
        "name": "docs-refresh",
        "computer": "",
        "repo": "acme-web",
        "branch": "docs/refresh",
        "state": "closed",
        "closed_days": 3,
        "headline": "Refresh the README",
        "since": 3 * D,
        "reply": "README and the API guide are up to date with the new env vars.",
        "prompts": [
            (
                3 * 24 * 60 + 30,
                "refresh the readme and the api guide, the env vars changed",
            )
        ],
        "files": [
            ("edit", "README.md", 3 * 24 * 60),
            ("edit", "docs/api-guide.md", 3 * 24 * 60),
        ],
        "pr": {"number": 38, "title": "Docs refresh"},
    },
    {
        "name": "search-ui",
        "computer": "",
        "repo": "acme-web",
        "branch": "feat/search",
        "state": "idle",
        "headline": "Build the search results page",
        "since": 3 * H,
        "reply": "Results load from /api/search and show 20 per page.",
        "prompts": [
            (400, "a search box in the header that opens a results page"),
            (190, "show 20 results per page with paging"),
        ],
        "files": [
            ("edit", "src/search/SearchBox.tsx", 190),
            ("edit", "src/search/Results.tsx", 185),
        ],
    },
    {
        "name": "db-migrate",
        "computer": "",
        "repo": "acme-api",
        "branch": "chore/postgres-16",
        "state": "asking",
        "headline": "Move to postgres 16",
        "since": 5 * MIN,
        "reply": "Should I backfill the new column in one statement or in batches?",
        "prompts": [
            (180, "upgrade to postgres 16 and write the alembic migrations"),
            (30, "the invoices table is 40m rows, careful with locks"),
        ],
        "files": [
            ("edit", "migrations/versions/0042_pg16.py", 25),
            ("read", "alembic.ini", 170),
        ],
    },
    {
        "name": "billing-webhooks",
        "computer": "mac-mini",
        "repo": "acme-api",
        "branch": "feat/webhook-retries",
        "state": "idle",
        "headline": "Retry failed payment webhooks",
        "since": 70 * MIN,
        "reply": "Failed deliveries are retried 3 times, then marked dead.",
        "prompts": [
            (260, "retry the payment provider webhooks when our handler fails"),
            (75, "mark them dead after 3 tries and show it in the admin"),
        ],
        "files": [
            ("edit", "src/billing/webhooks.py", 72),
            ("edit", "src/billing/retry_queue.py", 80),
        ],
        "pr": {"number": 44, "title": "Webhook retries"},
    },
    {
        "name": "header-nav",
        "computer": "mac-mini",
        "repo": "acme-web",
        "branch": "feat/new-navbar",
        "state": "idle",
        "headline": "Redesign the site navbar",
        "since": 35 * MIN,
        "reply": "The new navbar has the dropdown menus and collapses on mobile.",
        "prompts": [
            (320, "redesign the site navbar with dropdown menus"),
            (40, "collapse it to a burger menu on mobile"),
        ],
        "files": [
            ("edit", "src/layout/Header.tsx", 38),
            ("edit", "src/layout/NavMenu.tsx", 41),
        ],
    },
    {
        "name": "flaky-ci",
        "computer": "mac-mini",
        "repo": "acme-api",
        "branch": "fix/flaky-tests",
        "state": "idle",
        "headline": "Find the flaky tests",
        "since": 4 * H,
        "reply": "test_refunds fails 1 in 8 runs; it depends on test order.",
        "prompts": [(5 * 60, "ci fails randomly, find the flaky tests")],
        "files": [
            ("read", ".github/workflows/ci.yml", 290),
            ("edit", "tests/conftest.py", 250),
        ],
    },
    {
        "name": "perf-dashboard",
        "computer": "mac-mini",
        "repo": "acme-web",
        "branch": "perf/dashboard",
        "state": "idle",
        "headline": "Speed up the dashboard",
        "since": 25 * MIN,
        "reply": "Bundle is 1.9 MB; the chart library is 60% of it.",
        "prompts": [
            (150, "the dashboard takes 6 seconds to load, make it faster"),
            (28, "how big is the bundle now"),
        ],
        "files": [
            ("read", "vite.config.ts", 140),
            ("edit", "src/dashboard/Charts.tsx", 30),
        ],
    },
    {
        "name": "trainer",
        "computer": "rig",
        "repo": "ml-pipeline",
        "branch": "exp/lr-sweep",
        "state": "working",
        "headline": "Sweep the learning rate",
        "since": 1 * MIN,
        "reply": "Epoch 3: train loss 0.41, val loss 0.47.",
        "prompts": [
            (500, "sweep learning rates 1e-4 to 1e-3 with cosine decay"),
            (45, "use 1000 warmup steps"),
        ],
        "files": [("edit", "train.py", 44), ("edit", "configs/sweep.yaml", 46)],
    },
    {
        "name": "data-clean",
        "computer": "rig",
        "repo": "ml-pipeline",
        "branch": "data/dedupe",
        "state": "idle",
        "headline": "Dedupe the customer dataset",
        "since": 2 * H,
        "reply": "Removed 12,400 duplicate rows by email.",
        "prompts": [
            (600, "dedupe the customer dataset, the csv loader keeps duplicates"),
            (130, "match on email"),
        ],
        "files": [("edit", "data/clean.py", 125), ("edit", "data/loaders.py", 300)],
    },
    {
        "name": "eval-report",
        "computer": "rig",
        "repo": "ml-pipeline",
        "branch": "eval/report",
        "state": "closed",
        "closed_days": 6,
        "headline": "Write the eval report",
        "since": 6 * D,
        "reply": "The report has accuracy and the confusion matrix per model.",
        "prompts": [
            (
                6 * 24 * 60 + 20,
                "an eval report with accuracy and a confusion matrix per model",
            )
        ],
        "files": [("edit", "eval/report.py", 6 * 24 * 60)],
    },
]


def title(s: dict) -> str:
    """The row title: ``<computer>::<name>`` on another computer."""
    return "%s::%s" % (s["computer"], s["name"]) if s["computer"] else s["name"]


def T(name: str) -> str:
    """The row title of the session called ``name``."""
    return title(next(s for s in FLEET if s["name"] == name))


def _row(s: dict) -> dict:
    r = {
        "title": title(s),
        "path": (
            ROOTS[s["repo"]] + "-" + s["name"]
            if not s["computer"]
            else ROOTS[s["repo"]]
        ),
        "repo": s["repo"],
        "branch": s["branch"],
        "task_headline": s["headline"],
        "last_turn": s["reply"],
        "activity": s["state"],
        "activity_since": NOW - s["since"],
        "status": "running",
    }
    if s["state"] == "asking":
        r["asking"] = {"question": s["reply"]}
    if s["state"] == "asleep":
        r["activity"] = "idle"
        r["sleeping"] = True
    if s["state"] == "closed":
        r["activity"] = "closed"
        r["closed"] = {"id": s["name"], "at": NOW - s["closed_days"] * D}
    if s["computer"]:
        r.update(
            device=s["computer"], device_label=s["computer"], display_title=s["name"]
        )
    return r


def rows(case=None) -> List[dict]:
    """The fleet as ``GET /api/instances`` rows (closed ones as the placer's
    closed rows)."""
    return [_row(s) for s in FLEET]


def record(s: dict) -> dict:
    """The session's record, built the way the server builds it."""
    from backend.web.core import session_topics as st

    rec = st.blank()
    for ago, text in s["prompts"]:
        st.note_prompt(rec, text, NOW - ago * MIN)
    for op, path, ago in s["files"]:
        st.note_file(rec, op, path, NOW - ago * MIN)
    if s.get("pr"):
        st.note_pr(rec, s["pr"]["number"], s["pr"]["title"])
    return rec


def fleet_for(case=None) -> List[dict]:
    """The fleet with its records (the scorer's facts), as ``{"name",
    "topics"}``."""
    return [{"name": title(s), "topics": record(s)} for s in FLEET]


# --------------------------------------------------------------------------- #
# Held out: written before the scorer changed. Never tuned on.
# --------------------------------------------------------------------------- #
def _c(text, here, truth, kind):
    return {
        "text": text,
        "here": T(here) if here else "",
        "truth": T(truth) if truth else "",
        "kind": kind,
    }


HELD_OUT = [
    # follow-ups in the session in focus
    _c(
        "ok now the totals row is missing at the bottom",
        "csv-export",
        "csv-export",
        "follow",
    ),
    _c("still loops after logout tho", "login-fix", "login-fix", "follow"),
    _c(
        "make it remember the choice after a reload", "dark-mode", "dark-mode", "follow"
    ),
    _c("try lr 3e-4 and warmup 500 steps", "trainer", "trainer", "follow"),
    _c("debounce it, its firing on every key", "search-ui", "search-ui", "follow"),
    _c("also the logo is blurry on retina", "header-nav", "header-nav", "follow"),
    _c(
        "run it again 5 times and see if it still fails",
        "flaky-ci",
        "flaky-ci",
        "follow",
    ),
    _c("yes go with batches", "db-migrate", "db-migrate", "follow"),
    _c("and add a test for the empty case", "csv-export", "csv-export", "follow"),
    _c("dedupe on lowercased email too", "data-clean", "data-clean", "follow"),
    _c(
        "what happens if the retry also fails",
        "billing-webhooks",
        "billing-webhooks",
        "follow",
    ),
    _c(
        "can u check bundle size again after that",
        "perf-dashboard",
        "perf-dashboard",
        "follow",
    ),
    _c(
        "bump the limit to 120/min for admin keys", "rate-limit", "rate-limit", "follow"
    ),
    _c("commit it", "login-fix", "login-fix", "follow"),
    _c("whats the val loss now", "trainer", "trainer", "follow"),
    # back to a session from earlier
    _c(
        "that csv header thing, customer id should come first",
        "dark-mode",
        "csv-export",
        "back",
    ),
    _c(
        "the navbar dropdown overlaps the search box on mobile",
        "csv-export",
        "header-nav",
        "back",
    ),
    _c(
        "the login redirect is still broken on safari", "search-ui", "login-fix", "back"
    ),
    _c("for the migration use batches of 5000 rows", "trainer", "db-migrate", "back"),
    _c(
        "webhook retries should back off exponentially",
        "login-fix",
        "billing-webhooks",
        "back",
    ),
    _c(
        "the theme toggle flickers white on first load",
        "header-nav",
        "dark-mode",
        "back",
    ),
    _c(
        "conftest fixture is leaking db state between tests",
        "csv-export",
        "flaky-ci",
        "back",
    ),
    _c("warmup is too long, cut it to 200", "data-clean", "trainer", "back"),
    _c(
        "update the readme install steps for node 20",
        "dark-mode",
        "docs-refresh",
        "back",
    ),
    _c("the eval report should show f1 per class", "trainer", "eval-report", "back"),
    _c("limiter.py returns 500 instead of 429", "csv-export", "rate-limit", "back"),
    _c(
        "searchbox results flash empty before loading",
        "perf-dashboard",
        "search-ui",
        "back",
    ),
    _c(
        "also the dedupe drops rows with null emails", "login-fix", "data-clean", "back"
    ),
    _c(
        "lazy load the charts, its 6s to first paint",
        "header-nav",
        "perf-dashboard",
        "back",
    ),
    _c(
        "the csv exprot times out for big acounts again",
        "db-migrate",
        "csv-export",
        "back",
    ),
    _c("Header.tsx sticky on scroll pls", "dark-mode", "header-nav", "back"),
    _c("pr 41 needs the changelog line", "search-ui", "csv-export", "back"),
    _c("the alembic downgrade fails on the enum", "trainer", "db-migrate", "back"),
    # new things
    _c("set up sentry error tracking for acme-web", "csv-export", "", "new"),
    _c("write a script that backs up the prod db to s3", "login-fix", "", "new"),
    _c("build a tiny cli that lists our feature flags", "trainer", "", "new"),
    _c(
        "onboarding email sequence for trial users, draft the copy and the sending job",
        "dark-mode",
        "",
        "new",
    ),
    _c("add i18n to the web app, start with spanish", "search-ui", "", "new"),
    _c("make a public status page for the api", "header-nav", "", "new"),
    _c("port the image resizer to rust", "flaky-ci", "", "new"),
    _c("spin up a notebook comparing tokenizer speeds", "data-clean", "", "new"),
    _c("add audit logging for admin actions", "csv-export", "", "new"),
    _c("replace moment with date-fns everywhere", "perf-dashboard", "", "new"),
    _c("write a k6 load test for the public api", "login-fix", "", "new"),
]

# --------------------------------------------------------------------------- #
# Dev: written while tuning the scorer.
# --------------------------------------------------------------------------- #
DEV = [
    _c("also make it faster", "csv-export", "csv-export", "follow"),
    _c("hmm the burger icon doesnt close on tap", "header-nav", "header-nav", "follow"),
    _c(
        "batches. and add an index on created_at after",
        "db-migrate",
        "db-migrate",
        "follow",
    ),
    _c(
        "the 1e-3 run is diverging, drop it from the sweep",
        "trainer",
        "trainer",
        "follow",
    ),
    _c(
        "why does page 2 show the same results as page 1",
        "search-ui",
        "search-ui",
        "follow",
    ),
    _c(
        "ok fix test_refunds so it doesnt depend on order",
        "flaky-ci",
        "flaky-ci",
        "follow",
    ),
    _c("same for the settings page", "dark-mode", "dark-mode", "follow"),
    _c("push it and open the pr", "billing-webhooks", "billing-webhooks", "follow"),
    _c(
        "try code splitting the charts route",
        "perf-dashboard",
        "perf-dashboard",
        "follow",
    ),
    _c("did that fix it on chrome too?", "login-fix", "login-fix", "follow"),
    _c("how many rows are left", "data-clean", "data-clean", "follow"),
    _c("rename the file to invoices-<date>.csv", "csv-export", "csv-export", "follow"),
    _c("write tests for the burst case", "rate-limit", "rate-limit", "follow"),
    _c("looks good, merge it", "header-nav", "header-nav", "follow"),
    _c("again with batch size 64", "trainer", "trainer", "follow"),
    _c(
        "the header thing again - the csv one, amount should be last",
        "login-fix",
        "csv-export",
        "back",
    ),
    _c("header menu is cut off at 1024px", "csv-export", "header-nav", "back"),
    _c("cosine decay looks wrong after step 10k", "data-clean", "trainer", "back"),
    _c("SearchBox.tsx needs a clear button", "perf-dashboard", "search-ui", "back"),
    _c("the backfill, go with batches of 10k", "trainer", "db-migrate", "back"),
    _c(
        "dead webhooks should be retryable from the admin",
        "header-nav",
        "billing-webhooks",
        "back",
    ),
    _c(
        "theme should follow the system setting on mobile too",
        "search-ui",
        "dark-mode",
        "back",
    ),
    _c(
        "the samesite cookie fix broke the iframe embed",
        "dark-mode",
        "login-fix",
        "back",
    ),
    _c("test_refunds still flaky on ci", "csv-export", "flaky-ci", "back"),
    _c(
        "per api key limits should reset at midnight utc",
        "db-migrate",
        "rate-limit",
        "back",
    ),
    _c(
        "the dataset still has dupes with different casing",
        "login-fix",
        "data-clean",
        "back",
    ),
    _c(
        "confusion matrix labels are swapped in the eval",
        "trainer",
        "eval-report",
        "back",
    ),
    _c(
        "env vars section in the api guide is wrong now",
        "search-ui",
        "docs-refresh",
        "back",
    ),
    _c(
        "chart library is huge, swap it for something lighter",
        "flaky-ci",
        "perf-dashboard",
        "back",
    ),
    _c(
        "invoices_csv.py has a typo in the header row",
        "billing-webhooks",
        "csv-export",
        "back",
    ),
    _c("the 0042 migration needs a downgrade path", "data-clean", "db-migrate", "back"),
    _c(
        "results page should keep the query in the url",
        "header-nav",
        "search-ui",
        "back",
    ),
    _c(
        "csv header order + also the navbar is too tall on mobile",
        "dark-mode",
        "csv-export",
        "back",
    ),
    _c("add a dark mode to the admin emails", "csv-export", "", "new"),
    _c("write a job that deletes checkpoints older than a week", "trainer", "", "new"),
    _c("make a slack bot that posts our deploys", "search-ui", "", "new"),
    _c("add sso with google workspace", "login-fix", "", "new"),
    _c("build a changelog page on the site", "perf-dashboard", "", "new"),
    _c("set up dependabot for both repos", "flaky-ci", "", "new"),
    _c("new: a cli to seed the dev db with fake invoices", "dark-mode", "", "new"),
    _c("write the q1 planning doc outline", "db-migrate", "", "new"),
    _c("train a small classifier for support tickets", "data-clean", "", "new"),
    _c("add a cookie consent banner", "header-nav", "", "new"),
    _c("start a fresh session for the refunds api v2", "billing-webhooks", "", "new"),
]


# --------------------------------------------------------------------------- #
# Unseen: written after the tuning ended, at the lead's ask, and committed
# before it was scored even once. Never tuned on; scored once as written.
# --------------------------------------------------------------------------- #
UNSEEN = [
    _c("can it gzip the file too", "csv-export", "csv-export", "follow"),
    _c(
        "ok the redirect works now but the remember-me box is ignored",
        "login-fix",
        "login-fix",
        "follow",
    ),
    _c("the toggle icon should be a moon in dark", "dark-mode", "dark-mode", "follow"),
    _c(
        "highlight the matched words in each result", "search-ui", "search-ui", "follow"
    ),
    _c("whats the lock timeout set to", "db-migrate", "db-migrate", "follow"),
    _c(
        "log every retry with the attempt number",
        "billing-webhooks",
        "billing-webhooks",
        "follow",
    ),
    _c(
        "the dropdwon closes when the mouse leaves for a split second",
        "header-nav",
        "header-nav",
        "follow",
    ),
    _c("mark it quarantined instead of skipping it", "flaky-ci", "flaky-ci", "follow"),
    _c("lazy load the bottom charts", "perf-dashboard", "perf-dashboard", "follow"),
    _c("save a checkpoint every 2k steps", "trainer", "trainer", "follow"),
    _c(
        "also lowercase the emails before matching",
        "data-clean",
        "data-clean",
        "follow",
    ),
    _c(
        "and keep the old endpoint working for a week",
        "csv-export",
        "csv-export",
        "follow",
    ),
    _c("that didnt help, still a loop on iphone", "login-fix", "login-fix", "follow"),
    _c("go with option 2", "db-migrate", "db-migrate", "follow"),
    _c("show the total count above the list", "search-ui", "search-ui", "follow"),
    _c(
        "customer_id first, then the date, then amount", "trainer", "csv-export", "back"
    ),
    _c("the safari cookie thing, any news?", "header-nav", "login-fix", "back"),
    _c("tokens.css has the wrong grey for dark", "flaky-ci", "dark-mode", "back"),
    _c(
        "limiter.py should return a Retry-After header",
        "search-ui",
        "rate-limit",
        "back",
    ),
    _c("README still lists the old DATABASE_URL", "csv-export", "docs-refresh", "back"),
    _c("paging is off by one on the last page", "dark-mode", "search-ui", "back"),
    _c(
        "the 40m row table, do it in chunks overnight",
        "login-fix",
        "db-migrate",
        "back",
    ),
    _c(
        "retry_queue.py drops jobs on restart",
        "perf-dashboard",
        "billing-webhooks",
        "back",
    ),
    _c("NavMenu.tsx flickers on first open", "data-clean", "header-nav", "back"),
    _c("conftest fixture leaks the db between tests", "dark-mode", "flaky-ci", "back"),
    _c("Charts.tsx still renders twice", "csv-export", "perf-dashboard", "back"),
    _c(
        "warmup of 1000 is too long for the small model", "search-ui", "trainer", "back"
    ),
    _c("loaders.py should skip the header line", "trainer", "data-clean", "back"),
    _c(
        "per-model accuracy table is missing the f1",
        "data-clean",
        "eval-report",
        "back",
    ),
    _c("pr 44 has a failing check", "dark-mode", "billing-webhooks", "back"),
    _c("add a status page that shows uptime for the api", "csv-export", "", "new"),
    _c("write a slack bot that posts the daily signups", "login-fix", "", "new"),
    _c("set up renovate for dependency updates", "flaky-ci", "", "new"),
    _c("a script to anonymise the prod dump for local use", "db-migrate", "", "new"),
    _c("benchmark tokenizers on our support corpus", "trainer", "", "new"),
    _c("make a pricing page with three tiers", "header-nav", "", "new"),
    _c("translate the app into german", "dark-mode", "", "new"),
    _c("add two-factor auth with totp", "search-ui", "", "new"),
    _c("draft a postmortem template", "perf-dashboard", "", "new"),
    _c("port the image resizer to a lambda", "billing-webhooks", "", "new"),
]
