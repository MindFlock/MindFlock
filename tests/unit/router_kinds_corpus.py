"""The measuring set for the top box's router by KIND (brief w130).

Three fleets — v1-fleet (``fixtures/v1_fleet_instances.json``, what the
scratch app serves), an empty one, and a busy one (25 sessions over four
projects, names that share words) — and messages in many styles, each with
the wanted kind and place. :func:`score` places every message with
``prompt_router.split`` (model off, clock fixed) and counts each piece:

* ``right``          — it went where it should, or led with the right row
  (a command, Ask how something works, a session's state);
* ``asked_rightly``  — held, and a question was right (ambiguous), or the
  right place is offered first;
* ``asked_needless`` — held although the place was plain;
* ``wrong``          — sent, started or saved somewhere it should not go.

A want: ``session:<title>``, ``new`` / ``new:<project>``, ``idea``,
``schedule:<YYYY-MM-DD>``, ``remind`` / ``remind:<YYYY-MM-DD>``, ``help``,
``status:<title>``, ``command:<verb>`` / ``command:<verb>:<title>``,
``ask`` (any question is right, any send wrong) or ``ask:<title>`` (asked,
that session offered first). ``a|b`` accepts either.

``python -m tests.unit.router_kinds_corpus`` prints the table and misses.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import time
import types
from typing import Dict, List, Tuple

HERE = os.path.dirname(__file__)
#: Monday 28 Dec 2026, 10:00 local: every date below is read from here.
NOW = _dt.datetime(2026, 12, 28, 10, 0).timestamp()


def _v1() -> List[dict]:
    with open(os.path.join(HERE, "fixtures", "v1_fleet_instances.json")) as f:
        return json.load(f)


V1_PROJECTS = [
    {"path": "/scratch/repos/acme-web", "name": "acme-web"},
    {"path": "/scratch/repos/acme-api", "name": "acme-api"},
]


def _row(title, repo, task, **kw) -> dict:
    out = {
        "title": title,
        "repo": repo,
        "path": "/work/" + repo,
        "branch": "you/" + title,
        "task_headline": task,
        "activity": "idle",
        "activity_since": NOW - 3600,
    }
    out.update(kw)
    return out


#: 25 sessions, four projects, names that share words (api-*, docs-*,
#: search-*, billing-*, csv-*, deploy-*, mobile-*, infra-*).
BUSY: List[dict] = [
    _row("api-auth", "acme-api", "Add a password reset flow", activity="working"),
    _row(
        "api-docs",
        "acme-api",
        "Document the public endpoints",
        sleeping={"since": NOW - 9000},
    ),
    _row("api-rate-limit", "acme-api", "Per-key rate limiting for the public API"),
    _row("web-auth-page", "acme-web", "Restyle the login and signup pages"),
    _row("docs-search", "acme-web", "Make the docs site searchable"),
    _row("docs-refresh", "acme-web", "Rewrite the getting-started guide"),
    _row("search-index", "acme-api", "Rebuild the invoice search index nightly"),
    _row(
        "search-ui", "acme-web", "Search results page with filters", activity="working"
    ),
    _row(
        "billing-export",
        "acme-api",
        "Export invoices as CSV with a background job",
        activity="asking",
        asking={"kind": "dialog", "text": "Wants to run a command: uv add redis"},
    ),
    _row("billing-retry", "acme-api", "Retry failed card payments three times"),
    _row("csv-import", "acme-api", "Import customers from a CSV upload"),
    _row("deploy-staging", "infra", "Automate the staging deploy"),
    _row("deploy-checklist", "infra", "Write the production deploy checklist"),
    _row("mobile-push", "acme-mobile", "Push notifications for new invoices"),
    _row("mobile-login", "acme-mobile", "Face ID login on the phone app"),
    _row("infra-terraform", "infra", "Move the servers to terraform"),
    _row(
        "infra-backups", "infra", "Nightly database backups to S3", activity="offline"
    ),
    _row("flaky-ci", "acme-web", "Find out why the dashboard test is flaky"),
    _row("ci-cache", "infra", "Cache node_modules in CI"),
    _row(
        "theme-toggle",
        "acme-web",
        "Dark and light toggle on the dashboard",
        pr_merged=True,
    ),
    _row("dark-mode-emails", "acme-api", "Dark mode for the transactional emails"),
    _row("release-notes", "acme-web", "Draft the 2.0 release notes"),
    _row("usage-report", "acme-api", "Monthly usage report query", activity="limit"),
    _row(
        "worker-queue",
        "acme-api",
        "Pick a job queue for the workers",
        activity="asking",
        asking={
            "kind": "dialog",
            "select": True,
            "text": "Which queue should the workers use?",
            "choices": ["Redis", "SQS", "Postgres"],
        },
    ),
    _row("onboarding-tour", "acme-mobile", "First-run tour for the phone app"),
]
BUSY_PROJECTS = [
    {"path": "/work/" + n, "name": n}
    for n in ("acme-web", "acme-api", "acme-mobile", "infra")
]

#: (message, want, note) per fleet.
V1_CASES: List[Tuple[str, List[str], str]] = [
    # the reviewer's kinds, in other words
    (
        "no dont add redis, use the cache we already have",
        ["session:billing-export"],
        "a no",
    ),
    ("later: bump the node version in CI", ["idea"], "later colon"),
    ("for later look into moving ci to arm runners", ["idea"], "later no colon"),
    ("later look at the bundle size", ["idea"], "later first"),
    ("not now, but the sidebar could fold", ["idea"], "not now"),
    ("someday add a cli for exports", ["idea"], "someday"),
    ("eventually move billing to stripe", ["idea"], "eventually"),
    ("look into arm runners for later", ["idea"], "later at the end"),
    ("idea: a weekly digest email of merged PRs", ["idea"], "idea colon"),
    (
        "the release notes should mention the new dark mode toggle too",
        ["session:release-notes"],
        "words",
    ),
    (
        "usage report: also break it down by plan tier",
        ["session:usage-report"],
        "spaced name",
    ),
    ("stop everything", ["command:stop"], "stop all"),
    ("stop all sessions", ["command:stop"], "stop all"),
    ("how do i connect github?", ["help"], "app question"),
    ("how do i use this from my phone", ["help"], "app question"),
    ("where is the settings page", ["help"], "app question"),
    ("how can i link jira", ["help"], "app question"),
    ("what does needs you mean?", ["help"], "app question"),
    ("can i run sessions on another computer?", ["help"], "app question"),
    (
        "TypeError: Cannot read properties of undefined (reading 'map') at DashboardStats (stats.tsx:42)",
        ["ask"],
        "pasted error",
    ),
    (
        "acme-api: add rate limiting to the export endpoint",
        ["new:acme-api|ask"],
        "project first",
    ),
    ("billing: also gzip the csv", ["session:billing-export"], "part of a name"),
    ("wroker-schema go with sqlite", ["session:worker-schema"], "typo name"),
    ("worker-shcema: sqlite", ["session:worker-schema"], "typo name"),
    ("actually make that postgres", ["session:worker-schema"], "an answer"),
    (
        "tomorrow 9am remind me to review the db migration",
        ["remind:2026-12-29"],
        "remind with time",
    ),
    ("remind me to call the accountant", ["remind"], "remind no time"),
    ("remind me friday to renew the domain", ["remind:2027-01-01"], "remind friday"),
    ("dont let me forget the dentist on the 5th", ["remind:2027-01-05"], "remind date"),
    (
        "db migration agent closed? restart it",
        ["command:restart:db-migration"],
        "restart it",
    ),
    ("restart db-migration", ["command:restart:db-migration"], "restart"),
    ("pause search index", ["command:pause:search-index"], "pause spaced"),
    ("stop flaky-ci", ["command:stop:flaky-ci"], "stop one"),
    ("close the release notes session", ["command:close:release-notes"], "close"),
    ("resume docs-refresh", ["command:resume:docs-refresh"], "resume"),
    ("move flaky-ci to mac-mini", ["command:move:flaky-ci"], "move"),
    ("whats the status of theme toggle", ["status:theme-toggle"], "status"),
    ("is flaky ci done?", ["status:flaky-ci"], "status"),
    ("how is the db migration going", ["status:db-migration"], "status"),
    ("did search-index finish?", ["status:search-index"], "status"),
    ("any news on the api docs?", ["status:api-docs"], "status"),
    ("is worker-api stuck?", ["status:worker-api"], "status"),
    (
        "add a request id header to acme-api responses and also log it",
        ["new:acme-api"],
        "new in project",
    ),
    ("sure, run it", ["ask:billing-export"], "the one command waiting"),
    ("nightly deps: skip the major versions", ["session:nightly-deps"], "queued name"),
    ("nightly-deps pin react to 18", ["session:nightly-deps"], "queued name"),
    ("write tests for the csv export and the api docs examples", ["ask"], "two things"),
    ("api docs - list the rate limits too", ["session:api-docs"], "spaced name"),
    ("can you make the dashboard load faster", ["ask|new"], "vague near many"),
    (
        "in acme-web, upgrade react to 19 next week",
        ["schedule:2027-01-04"],
        "next week",
    ),
    (
        "acme-api: friday at 3pm rotate the staging keys",
        ["schedule:2027-01-01"],
        "friday",
    ),
    ("where does acme-web run? https://staging.acme.test", ["ask"], "question + url"),
    ("https://staging.acme.test", ["ask"], "bare url"),
    (
        "orchestrator tell worker-api to use the new schema",
        ["session:orchestrator"],
        "first name",
    ),
    ("tell worker-api to use the new schema", ["session:worker-api"], "tell"),
    ("@flaky-ci run the dashboard test 20 times", ["session:flaky-ci"], "at name"),
    (
        "flaky ci - try running the dashboard test 20 times",
        ["session:flaky-ci"],
        "spaced",
    ),
    ("docs refresh: add a windows section", ["session:docs-refresh"], "spaced colon"),
    (
        "the getting-started guide should mention windows",
        ["session:docs-refresh"],
        "topic",
    ),
    ("postgres", ["session:worker-schema|ask"], "menu option"),
    ("go with sqlite", ["session:worker-schema"], "menu option"),
    ("yes", ["ask"], "bare yes, two asking"),
    ("go ahead", ["ask"], "vague"),
    ("it still doesnt work", ["ask"], "vague"),
    ("hmm", ["ask"], "fragment"),
    ("the dashboard", ["ask"], "fragment"),
    ("every monday at 9 check the dependencies in acme-web", ["schedule"], "every"),
    (
        "every weekday at 8am summarise new issues in acme-api",
        ["schedule:2026-12-29|schedule"],
        "every weekday",
    ),
    ("tonight, rebuild the search index", ["schedule:2026-12-28"], "tonight"),
    (
        "in 2 hours run the full test suite in acme-web",
        ["schedule:2026-12-28"],
        "in 2 hours",
    ),
    (
        "next tuesday clean up the old branches in acme-api",
        ["schedule:2027-01-05"],
        "next tuesday",
    ),
    ("on the 5th bump the versions in acme-web", ["schedule:2027-01-05"], "on the 5th"),
    ("sometime next month redo the onboarding docs", ["ask"], "unclear time"),
    (
        "thursday morning, run the load test against staging in acme-api",
        ["schedule:2026-12-31"],
        "thursday",
    ),
    ("add a 404 page to acme-web", ["new:acme-web"], "new"),
    ("set up sentry in acme-web", ["new:acme-web"], "new"),
    (
        "write a script in acme-api that deletes logs older than 30 days",
        ["new:acme-api"],
        "new",
    ),
    ("fix the typo in the README footer", ["new|ask"], "no project"),
    ("translate the homepage into french in acme-web", ["new:acme-web"], "new"),
    (
        "the friday report export is broken in acme-api",
        ["new:acme-api|ask|session:billing-export"],
        "friday not a time",
    ),
    ("the deploy failed on friday, look at the logs", ["ask|new"], "past friday"),
    ("why is it so slow", ["ask"], "vague question"),
    ("whats going on", ["ask"], "vague question"),
    (
        "docs search on the mac mini - also index the changelog",
        ["session:mac-mini::docs-search"],
        "remote session: reachable, it goes to its queue there (wave 1.35)",
    ),
    ("use the cache we already have", ["session:billing-export|ask"], "reply"),
    ("never mind", ["ask"], "vague"),
]

EMPTY_CASES: List[Tuple[str, List[str], str]] = [
    ("add a login page", ["new"], "new"),
    ("set up a github action that runs lint on every push", ["new"], "new, every"),
    ("write unit tests for the money helpers", ["new"], "new"),
    ("how do i connect github?", ["help"], "help"),
    ("how do i add a project", ["help"], "help"),
    ("where are my settings?", ["help"], "help"),
    ("what is a route?", ["help"], "help"),
    ("later: dark mode", ["idea"], "idea"),
    ("for later try bun", ["idea"], "idea"),
    ("someday a mobile app", ["idea"], "idea"),
    ("remind me to pay the invoice tomorrow", ["remind:2026-12-29"], "remind"),
    (
        "remind me next week to renew the cert",
        ["remind:2027-01-04"],
        "remind next week",
    ),
    ("friday at 3pm rotate the staging keys", ["schedule:2027-01-01"], "friday"),
    ("next week upgrade react", ["schedule:2027-01-04"], "next week"),
    (
        "every night at 2 back up the database",
        ["schedule:2026-12-29|schedule"],
        "every",
    ),
    ("tomorrow morning bump the deps", ["schedule:2026-12-29"], "tomorrow"),
    ("in 30 minutes run the smoke test", ["schedule:2026-12-28"], "in 30 min"),
    ("https://example.com/issue/42", ["ask"], "bare url"),
    (
        'Traceback (most recent call last):\n  File "app.py", line 3',
        ["ask"],
        "pasted error",
    ),
    ("why does it crash", ["ask"], "question"),
    ("yes", ["ask"], "bare yes"),
    ("ok", ["ask"], "fragment"),
    ("stop everything", ["command:stop"], "stop all"),
    ("the login", ["ask"], "fragment"),
    ("after lunch clean the logs", ["ask"], "unclear time"),
    ("please add a health endpoint", ["new"], "new"),
    ("can you make a changelog page", ["new"], "request"),
    ("we need to add rate limiting", ["new"], "need to"),
    ("refactor the auth module", ["new"], "new"),
    ("is there a way to use my phone?", ["help"], "help"),
    # Days the words are about, never when (u10, the phone walk: a new
    # person's first task was held as "“Monday” is not a time I can read").
    (
        "change the opening hours on the site to Monday to Saturday",
        ["new"],
        "days it is about",
    ),
    ("show Mon-Fri on the contact page", ["new"], "days it is about"),
    ("fix the banner that says open Monday", ["new"], "days it is about"),
    ("make the footer say we are closed on Sunday", ["new"], "days it is about"),
    ('put "Open Tuesday" on the banner', ["new"], "days in quotes"),
    (
        "every friday change the banner to say open monday to saturday",
        ["schedule:2027-01-01|schedule"],
        "every, and days it is about",
    ),
    ("from monday to friday run the tests at 9am", ["ask"], "a range said as when"),
]

BUSY_CASES: List[Tuple[str, List[str], str]] = [
    (
        "api auth: the reset link should expire in 15 minutes",
        ["session:api-auth"],
        "spaced",
    ),
    ("@api-docs add the error codes table", ["session:api-docs"], "at name"),
    (
        "api rate limit - use 100 a minute per key",
        ["session:api-rate-limit"],
        "spaced 3",
    ),
    ("tell web-auth-page to center the form", ["session:web-auth-page"], "tell"),
    (
        "docs search: index the changelog too",
        ["session:docs-search"],
        "shares docs/search",
    ),
    ("search ui needs a loading state", ["session:search-ui"], "shares search"),
    ("search index: skip archived invoices", ["session:search-index"], "shares search"),
    (
        "billing retry should wait an hour between tries",
        ["session:billing-retry"],
        "shares billing",
    ),
    ("billing export: go ahead", ["session:billing-export"], "shares billing"),
    ("csv import must handle quoted commas", ["session:csv-import"], "csv"),
    ("deploy staging: use the new docker image", ["session:deploy-staging"], "deploy"),
    (
        "deploy checklist should list the db backup first",
        ["session:deploy-checklist"],
        "deploy",
    ),
    (
        "mobile push: group notifications per customer",
        ["session:mobile-push"],
        "mobile",
    ),
    ("mobile login - fall back to the passcode", ["session:mobile-login"], "mobile"),
    ("infra terraform: put state in s3", ["session:infra-terraform"], "infra"),
    ("tell infra-backups to keep 30 days", ["session:infra-backups"], "offline"),
    ("ci cache should key on the lockfile", ["session:ci-cache"], "ci"),
    ("dark mode emails: invert the logo", ["session:dark-mode-emails"], "dark"),
    (
        "theme toggle forgets the choice after a reload",
        ["session:theme-toggle"],
        "merged",
    ),
    ("onboarding tour: add a skip button", ["session:onboarding-tour"], "name"),
    ("redis", ["session:worker-queue|ask"], "menu option"),
    ("go with sqs", ["session:worker-queue"], "menu option"),
    ("sure, run it", ["ask:billing-export"], "command waiting"),
    ("api-auht make the tokens shorter", ["session:api-auth"], "typo"),
    ("serach-index rebuild from scratch", ["session:search-index"], "typo"),
    ("mobile-pus: badge count", ["session:mobile-push"], "typo"),
    ("pause search ui", ["command:pause:search-ui"], "pause"),
    ("stop api-auth", ["command:stop:api-auth"], "stop"),
    ("restart the infra backups agent", ["command:restart:infra-backups"], "restart"),
    (
        "infra backups is offline again, restart it",
        ["command:restart:infra-backups"],
        "restart it",
    ),
    ("close docs-refresh", ["command:close:docs-refresh"], "close"),
    ("reopen theme-toggle", ["command:reopen:theme-toggle"], "reopen"),
    ("stop all agents", ["command:stop"], "stop all"),
    ("whats the status of search ui", ["status:search-ui"], "status"),
    ("is api-auth done?", ["status:api-auth"], "status"),
    ("how is mobile push going?", ["status:mobile-push"], "status"),
    ("did the deploy checklist finish", ["status:deploy-checklist"], "status"),
    ("any progress on infra terraform?", ["status:infra-terraform"], "status"),
    ("is billing retry stuck?", ["status:billing-retry"], "status"),
    ("how do i connect github?", ["help"], "help"),
    ("how do i pair my phone", ["help"], "help"),
    ("where is the routes page?", ["help"], "help"),
    ("what does the amber dot mean?", ["help|ask"], "help"),
    ("how can i stop all sessions at night?", ["help"], "help with stop words"),
    (
        "remind me to review the terraform plan tomorrow at 4pm",
        ["remind:2026-12-29"],
        "remind",
    ),
    ("remind me on friday to check the backups", ["remind:2027-01-01"], "remind"),
    ("remind me to call sam", ["remind"], "remind"),
    ("later: split the api into services", ["idea"], "idea"),
    ("for later look at graphql", ["idea"], "idea"),
    ("maybe one day support SAML", ["idea"], "idea"),
    ("not now - a status page", ["idea"], "idea"),
    ("eventually shard the database", ["idea"], "idea"),
    (
        "friday at 3pm rotate the staging keys in infra",
        ["schedule:2027-01-01"],
        "friday",
    ),
    (
        "acme-api: friday at 3pm rotate the staging keys",
        ["schedule:2027-01-01"],
        "friday project",
    ),
    ("next week upgrade react in acme-web", ["schedule:2027-01-04"], "next week"),
    ("in acme-mobile, bump expo next week", ["schedule:2027-01-04"], "next week"),
    ("tomorrow at 7am run the load test in infra", ["schedule:2026-12-29"], "tomorrow"),
    ("tonight rotate the logs in infra", ["schedule:2026-12-28"], "tonight"),
    (
        "in 3 days re-run the usage report query in acme-api",
        ["schedule:2026-12-31"],
        "in 3 days",
    ),
    (
        "on the 15th send the invoice digest in acme-api",
        ["schedule:2027-01-15"],
        "on the 15th",
    ),
    (
        "every monday triage the open issues in acme-web",
        ["schedule:2027-01-04|schedule"],
        "every",
    ),
    (
        "every night at 1 vacuum the db in infra",
        ["schedule:2026-12-29|schedule"],
        "every",
    ),
    ("at the end of the sprint clean the flags", ["ask"], "unclear"),
    ("before the release update the screenshots", ["ask"], "unclear"),
    ("add a sitemap to acme-web", ["new:acme-web"], "new"),
    ("set up dependabot in acme-api", ["new:acme-api"], "new"),
    ("acme-mobile: add a settings screen", ["new:acme-mobile"], "project first"),
    ("in infra, add a grafana dashboard for the queue", ["new:infra"], "project first"),
    ("add an admin page that lists customers to acme-web", ["new:acme-web"], "new"),
    ("create a seed script with fake customers in acme-api", ["new:acme-api"], "new"),
    ("translate the app into spanish", ["new|ask"], "new no project"),
    ("https://github.com/acme/acme-web/issues/88", ["ask"], "bare url"),
    ("ReferenceError: foo is not defined", ["ask"], "pasted error"),
    ("npm ERR! code ERESOLVE", ["ask"], "pasted error"),
    ("the search", ["ask"], "fragment, shared word"),
    ("docs", ["ask"], "one shared word"),
    ("api", ["ask"], "one shared word"),
    (
        "billing",
        ["ask|session:billing-export|session:billing-retry"],
        "one shared word",
    ),
    ("why is the build so slow?", ["ask"], "question"),
    ("whats up", ["ask"], "vague"),
    ("ok do it", ["ask:billing-export|ask"], "vague ok"),
    ("revert that", ["ask"], "vague"),
    ("yes", ["ask"], "bare yes"),
    ("no", ["ask"], "bare no"),
    ("fix the search", ["ask"], "two search sessions"),
    ("the docs are wrong", ["ask"], "two docs sessions"),
    ("the deploy is broken", ["ask"], "two deploy sessions"),
    ("the login is broken on the phone", ["session:mobile-login|ask"], "words"),
    ("write tests for the csv import and the billing retry", ["ask"], "two things"),
    (
        "tell docs-search and docs-refresh to use the new logo",
        ["ask|session:docs-search"],
        "two names",
    ),
    (
        "@docs-search @docs-refresh use the new logo",
        ["session:docs-search"],
        "two at names",
    ),
    (
        "search-ui tell search-index to add a facet field",
        ["session:search-ui"],
        "first name",
    ),
    ("the password reset email goes to spam", ["session:api-auth|ask"], "topic"),
    ("the toggle flashes white on load", ["session:theme-toggle|ask"], "topic merged"),
    ("monthly usage numbers look wrong", ["session:usage-report|ask"], "topic limit"),
    ("face id fails on older iphones", ["session:mobile-login|ask"], "topic"),
    ("terraform state lock times out", ["session:infra-terraform|ask"], "topic"),
    ("move api-auth to mac-mini", ["command:move:api-auth"], "move"),
    ("move the button to the left", ["ask|new"], "move is work"),
    ("close the modal when you click outside", ["ask|new"], "close is work"),
    ("stop the search ui from flickering", ["session:search-ui|ask"], "stop is work"),
    ("pause the video when the tab is hidden", ["ask|new"], "pause is work"),
    (
        "restart the dev server after a config change in acme-web",
        ["new:acme-web|ask"],
        "restart is work",
    ),
    (
        "could you check why the queue is slow",
        ["ask|session:worker-queue"],
        "request vague",
    ),
    ("hmm ok so for later: a dark theme for the docs", ["idea"], "aside idea"),
    ("note to self: buy more runners", ["remind"], "note to self"),
    (
        "the friday digest email is empty",
        ["ask|session:dark-mode-emails|new"],
        "friday in a name",
    ),
    (
        "api docs and the release notes both need the new error format",
        ["ask|session:api-docs|session:release-notes"],
        "two sessions",
    ),
    ("usage report: group by plan", ["session:usage-report"], "at its limit"),
]

FLEETS = {
    "v1-fleet": (_v1, V1_PROJECTS, V1_CASES),
    "empty": (lambda: [], [{"path": "/work/app", "name": "app"}], EMPTY_CASES),
    "busy": (lambda: [dict(r) for r in BUSY], BUSY_PROJECTS, BUSY_CASES),
}


def _guess_for(projects):
    def guess(text):
        low = str(text or "").lower()
        for p in sorted(projects, key=lambda p: -len(p["name"])):
            if p["name"].lower() in low:
                return {"kind": "repo", "path": p["path"], "name": p["name"]}
        if len(projects) == 1:
            return {
                "kind": "repo",
                "path": projects[0]["path"],
                "name": projects[0]["name"],
            }
        return None

    return guess


def _got(piece: dict) -> Tuple[str, str]:
    """``(what, detail)``: what the piece does, as a want spells it."""
    if piece.get("ask") == "command":
        c = piece.get("command") or {}
        return "command", "command:%s%s" % (
            c.get("verb", ""),
            (":" + c["title"]) if c.get("title") else "",
        )
    if piece.get("ask") == "help":
        return "help", "help"
    if piece.get("ask") == "status":
        return "status", "status:" + str(piece.get("look") or "")
    to = piece.get("to")
    if not to:
        first = (piece.get("choices") or [{}])[0]
        return "held", "ask:" + str(first.get("title") or first.get("kind") or "")
    k = to.get("kind")
    if k == "session":
        return "sent", "session:" + str(to.get("title") or "")
    if k == "new":
        return "sent", "new:" + str(to.get("repo_name") or "")
    if k in ("schedule", "remind"):
        day = str((to.get("schedule") or {}).get("once") or to.get("due") or "")[:10]
        return "sent", k + (":" + day if day else "")
    return "sent", str(k)


def _matches(detail: str, want: str) -> bool:
    if want == detail:
        return True
    # "command:stop" accepts a stop of anything; "new" any project; "schedule"
    # any date; "remind" with no date only a reminder with none.
    if (
        want in ("new", "schedule")
        or want.startswith("command:")
        and want.count(":") == 1
    ):
        return detail.split(":")[0] == want.split(":")[0] and (
            not want.startswith("command:") or detail.startswith(want)
        )
    return False


def score_one(pieces: List[dict], want: List[str]) -> Tuple[str, str]:
    """→ ``(verdict, detail)`` for one message (its pieces)."""
    verdicts = []
    for i, p in enumerate(pieces):
        ok = (want[i] if i < len(want) else want[-1]).split("|")
        what, detail = _got(p)
        if any(_matches(detail, w) for w in ok):
            verdicts.append("right")
            continue
        if what in ("command", "help", "status", "held"):
            if "ask" in ok or (
                what == "held" and any(w.startswith("ask:") and detail == w for w in ok)
            ):
                verdicts.append("asked_rightly")
            elif (
                what == "held"
                and (p.get("why") or "").startswith("It doesn't say which project")
                and any(w == "new" for w in ok)
            ):
                verdicts.append("asked_rightly")  # several projects, none said
            else:
                verdicts.append("asked_needless")
            continue
        verdicts.append("wrong")
    for v in ("wrong", "asked_needless", "asked_rightly"):
        if v in verdicts:
            return v, " ; ".join(_got(p)[1] for p in pieces)
    return "right", " ; ".join(_got(p)[1] for p in pieces)


def score(pr, mk=None, tries: int = 1) -> Dict[str, object]:
    """Place every message of every fleet → counts, misses and the slowest
    message (ms, and its text). With ``tries`` > 1 each message is placed that
    many times and its time is the least of them: a pause that is not the
    router's (another process, a GC) lands on one try, while a message that
    is really slow is slow every time."""
    from backend.web.core import message_kind as _mk

    mk = mk or _mk
    kept = mk.time
    mk.time = types.SimpleNamespace(time=lambda: NOW)
    counts = {
        "messages": 0,
        "right": 0,
        "asked_rightly": 0,
        "asked_needless": 0,
        "wrong": 0,
    }
    misses: List[str] = []
    per: Dict[str, Dict[str, int]] = {}
    slowest = 0.0
    slowest_text = ""
    try:
        for fleet, (rows_of, projects, cases) in FLEETS.items():
            rows = rows_of()
            guess = _guess_for(projects)
            per[fleet] = {
                "messages": 0,
                "right": 0,
                "asked_rightly": 0,
                "asked_needless": 0,
                "wrong": 0,
            }
            for text, want, note in cases:
                took = []
                for _ in range(max(1, tries)):
                    t0 = time.perf_counter()
                    pieces = pr.split(
                        text,
                        rows,
                        settings={"model": "words"},
                        guess=guess,
                        projects=projects,
                    )
                    took.append((time.perf_counter() - t0) * 1000)
                if min(took) > slowest:
                    slowest, slowest_text = min(took), text
                verdict, detail = score_one(pieces, want)
                counts["messages"] += 1
                counts[verdict] += 1
                per[fleet]["messages"] += 1
                per[fleet][verdict] += 1
                if verdict != "right":
                    misses.append(
                        "%s %s %r → %s; wanted %s (%s)"
                        % (verdict.upper(), fleet, text, detail, want, note)
                    )
    finally:
        mk.time = kept
    return {
        "counts": counts,
        "per": per,
        "misses": misses,
        "slowest_ms": slowest,
        "slowest_text": slowest_text,
    }


def report(pr) -> str:
    got = score(pr)
    c = got["counts"]
    lines = [
        "%(messages)d messages: %(right)d right, %(asked_rightly)d asked rightly, "
        "%(asked_needless)d asked needlessly, %(wrong)d WRONG" % c,
        "needless questions: %.1f %% · slowest message: %.1f ms"
        % (100.0 * c["asked_needless"] / max(1, c["messages"]), got["slowest_ms"]),
    ]
    for fleet, n in got["per"].items():
        lines.append(
            "  %-9s %(messages)3d: %(right)d right, %(asked_rightly)d asked rightly, "
            "%(asked_needless)d needless, %(wrong)d wrong" % n
            if False
            else "  %-9s %3d: %d right, %d asked rightly, %d needless, %d wrong"
            % (
                fleet,
                n["messages"],
                n["right"],
                n["asked_rightly"],
                n["asked_needless"],
                n["wrong"],
            )
        )
    lines += ["  " + m for m in got["misses"]]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    from backend.web.core import prompt_router

    print(report(prompt_router))
