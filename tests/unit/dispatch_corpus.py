"""The measuring set for Dispatch's no-model path (wave 1.28 "right session").

A fleet shaped like the preview's (``scripts/mfpreview/scenarios.py``: the
v1-fleet states plus the sky sessions), with work that merged, sleeps or
was closed, and messages a person really types at it: names, half-remembered
names, the topic only, "that bug from yesterday", follow-ups on finished
work, two thoughts in one, new work, ideas, schedules and plainly ambiguous
ones. :func:`score` places every message with ``prompt_router.split`` and
the model OFF (``settings={"model": "words"}``), and counts each piece:

* ``right``  — it went where the person meant, by itself;
* ``asked``  — held for the person to pick (``asked_one``: of those, the
  ones that had one right place, which a question only delays: one click,
  but a question for every second message is a fight too);
* ``wrong``  — sent somewhere the person did not mean. Counted by kind:
  ``wrong_session`` (another session got it), ``duplicate`` (a new session
  for work a session already has), ``into_session`` (new work, an idea or a
  schedule typed into a running agent), ``other``.

A wrong send costs far more than a question, so the test pins ``wrong`` at
at 0, ``asked_one`` under a ceiling and ``right`` above a line. ``python -m
tests.unit.dispatch_corpus`` prints the table and every miss.
"""

from __future__ import annotations

import time
from typing import Dict, List, Optional, Tuple

NOW = time.time()
DAY = 86400.0


def _row(title, repo, task, **kw) -> dict:
    out = {
        "title": title,
        "repo": repo,
        "path": "/Users/you/acme/" + repo,
        "branch": "you/" + title,
        "task_headline": task,
        "activity": "idle",
        "activity_since": NOW - 3600,
    }
    out.update(kw)
    return out


#: The live sessions (GET /api/instances rows), one per state.
FLEET: List[dict] = [
    _row(
        "api-auth",
        "acme-api",
        "Add a password reset flow to the auth API",
        activity="working",
        activity_since=NOW - 60,
        last_turn="Wrote app/reset.py and tests/test_reset.py",
    ),
    _row(
        "billing-export",
        "acme-api",
        "Export invoices as CSV with a background job",
        activity="asking",
        # A permission prompt, as GET /api/instances shows one (core.asking).
        asking={
            "kind": "dialog",
            "text": "Wants to run a command: uv add redis",
            "dialog": {"command": "uv add redis", "options": []},
        },
        last_turn="The export needs a job queue; I'll add redis.",
    ),
    _row(
        "docs-refresh",
        "acme-web",
        "Rewrite the getting-started guide",
        last_turn="Rewrote docs/getting-started.md with install, run and deploy steps.",
    ),
    _row("search-index", "acme-api", "Rebuild the search index nightly"),
    _row(
        "flaky-ci",
        "acme-web",
        "Find out why the dashboard test is flaky",
        activity_since=NOW - 7200,
    ),
    _row("release-notes", "acme-web", "Draft the 1.4 release notes"),
    _row(
        "db-migration",
        "acme-api",
        "Migrate the invoices table to the new schema",
        activity="offline",
    ),
    _row(
        "orchestrator",
        "acme-web",
        "Ship the new dashboard: split it across workers",
        activity="working",
        activity_since=NOW - 30,
    ),
    _row(
        "worker-ui",
        "acme-web",
        "Build the dashboard cards",
        activity="working",
        parent="orchestrator",
    ),
    _row(
        "worker-api",
        "acme-web",
        "Add the dashboard stats endpoint client",
        parent="orchestrator",
    ),
    _row(
        "worker-schema",
        "acme-web",
        "Pick the database for the dashboard stats",
        activity="asking",
        # Claude's question tool: a menu, its options on the row.
        asking={
            "kind": "dialog",
            "select": True,
            "text": "Which database should the dashboard stats use?",
            "choices": ["Postgres", "SQLite", "Redis"],
        },
        parent="orchestrator",
        last_turn="Which database should the dashboard stats use? Postgres, SQLite or Redis",
    ),
    _row(
        "theme-toggle",
        "acme-web",
        "Add a dark/light toggle to the dashboard",
        pr_merged=True,
        pr_url="https://github.com/acme/acme-web/pull/312",
        activity_since=NOW - 2 * DAY,
    ),
    _row(
        "api-docs",
        "acme-api",
        "Document the public API endpoints",
        sleeping={"since": NOW - 5 * 3600, "reason": "idle"},
        last_turn="Documented the 12 public endpoints in docs/api.md.",
    ),
    _row(
        "usage-report",
        "acme-api",
        "Write the monthly usage report query",
        activity="limit",
    ),
    _row(
        "rate-limit-plan",
        "acme-api",
        "Plan a per-key rate limiter for the public API",
        activity="asking",
        asking={"kind": "dialog", "text": "Would you like to proceed?"},
    ),
    _row(
        "csv-polish",
        "acme-api",
        "Make the CSV export handle commas in names",
    ),
]

#: Sessions closed lately (Recently closed entries): pdf-receipts three days
#: ago is still a place; old-spike, closed 20 days ago, is not.
CLOSED: List[dict] = [
    {
        "id": "pdf-receipts-1",
        "title": "pdf-receipts",
        "branch": "you/pdf-receipts",
        "folder": "/Users/you/acme/acme-api",
        "closed_at_s": NOW - 3 * DAY,
        "data": {
            "title": "pdf-receipts",
            "path": "/Users/you/acme/acme-api",
            "prompt": "Email a PDF receipt after each payment",
        },
        "merged": True,
    },
    {
        "id": "old-spike-1",
        "title": "old-spike",
        "branch": "you/old-spike",
        "folder": "/Users/you/acme/acme-api",
        "closed_at_s": NOW - 20 * DAY,
        "data": {
            "title": "old-spike",
            "path": "/Users/you/acme/acme-api",
            "prompt": "Spike: try a GraphQL layer",
        },
    },
]

#: (message, [expected place per piece], note). A place: a session's title,
#: "new", "idea", "schedule", or "ask" (ambiguous: holding it is right,
#: any send is wrong). "a|b" accepts either. "+a": this sentence may stay
#: one piece with the one before (it goes on about it).
CASES: List[Tuple[str, List[str], str]] = [
    # --- names, typed as named -----------------------------------------------
    ("@api-auth make the reset tokens last 15 minutes", ["api-auth"], "name"),
    ("tell flaky-ci to run the dashboard test 50 times", ["flaky-ci"], "name"),
    ("api-docs: add the error codes table", ["api-docs"], "name"),
    (
        "for the release notes session: put breaking changes first",
        ["release-notes"],
        "name",
    ),
    ("ask worker-ui to make the cards stack on phones", ["worker-ui"], "name"),
    ("@db-migration keep the old column until next release", ["db-migration"], "name"),
    ("search-index: skip archived invoices", ["search-index"], "name"),
    (
        "tell theme-toggle the toggle forgets the choice after a reload",
        ["theme-toggle"],
        "name, merged",
    ),
    ("@csv-polish quote fields that contain newlines too", ["csv-polish"], "name"),
    ("tell usage-report to group by customer", ["usage-report"], "name, at its limit"),
    ("worker-schema: Postgres", ["worker-schema"], "name, answers its question"),
    (
        "tell pdf-receipts the currency symbol is wrong",
        ["pdf-receipts"],
        "name, closed",
    ),
    # --- half-remembered names ------------------------------------------------
    ("@api-auht the reset email needs a subject line", ["api-auth|ask"], "typo name"),
    ("tell the flaky one to try again", ["flaky-ci"], "part of the name"),
    (
        "the release-note session should mention the new export",
        ["release-notes"],
        "name almost",
    ),
    (
        "@theme-toggel the toggle icon is blurry",
        ["theme-toggle|ask"],
        "typo name, merged",
    ),
    ("billing export: go ahead with redis", ["billing-export"], "name, spaced"),
    ("tell search index to run at 2am instead", ["search-index"], "name, spaced"),
    (
        "tell the docs one to add a Windows section",
        ["ask|docs-refresh|api-docs"],
        "docs is two sessions",
    ),
    (
        "rate limit plan: use 100 requests a minute per key",
        ["rate-limit-plan"],
        "spaced name",
    ),
    ("the csv polish thing should also trim spaces", ["csv-polish"], "name inside"),
    (
        "in the db migration, add an index on customer_id",
        ["db-migration"],
        "name inside",
    ),
    # --- the topic only -------------------------------------------------------
    (
        "The password reset tokens should expire after 15 minutes, not 30.",
        ["api-auth|ask"],
        "topic, working",
    ),
    ("Make the getting-started guide mention Windows.", ["docs-refresh"], "topic"),
    (
        "The dashboard test is still flaky on CI, run it 50 times to see.",
        ["flaky-ci"],
        "topic",
    ),
    (
        "Put the breaking changes at the top of the 1.4 release notes.",
        ["release-notes"],
        "topic",
    ),
    (
        "The invoices table migration should keep the old schema column for a release.",
        ["db-migration"],
        "topic",
    ),
    (
        "Rebuild the search index from scratch, it is missing last week's invoices.",
        ["search-index"],
        "topic",
    ),
    (
        "The monthly usage report query should group by customer.",
        ["usage-report"],
        "topic",
    ),
    (
        "The CSV export breaks when a name has a comma in it.",
        ["csv-polish|ask"],
        "topic, two csv sessions",
    ),
    (
        "Per-key rate limiter: 100 requests a minute, burst of 20.",
        ["rate-limit-plan"],
        "topic",
    ),
    (
        "The dashboard cards should stack on small screens.",
        ["worker-ui|ask"],
        "topic, working worker",
    ),
    (
        "Document the webhook endpoints in the public API docs too.",
        ["api-docs"],
        "topic, asleep",
    ),
    (
        "The dashboard stats endpoint client should retry once on a timeout.",
        ["worker-api"],
        "topic",
    ),
    (
        "The getting-started guide has a broken link to the deploy page.",
        ["docs-refresh"],
        "topic",
    ),
    (
        "Release notes: thank the two outside contributors.",
        ["release-notes"],
        "topic, colon",
    ),
    (
        "The background job for the invoice CSV export should email when done.",
        ["billing-export|ask"],
        "topic, asking",
    ),
    # --- vague, half a memory ------------------------------------------------
    ("that bug from yesterday is back", ["ask"], "vague"),
    ("can you look at the thing we talked about this morning", ["ask"], "vague"),
    ("it still doesn't work", ["ask"], "vague"),
    ("same problem as before, try the other approach", ["ask"], "vague"),
    ("the one you were doing earlier, finish it", ["ask"], "vague"),
    ("go ahead", ["ask"], "vague"),
    ("yes do that", ["ask"], "vague"),
    ("revert what you just did", ["ask"], "vague"),
    # --- follow-ups on finished work (merged, asleep, closed) -----------------
    (
        "The dark mode toggle forgets the choice after a reload.",
        ["theme-toggle"],
        "merged",
    ),
    ("The light/dark toggle has no keyboard focus ring.", ["theme-toggle"], "merged"),
    (
        "The PDF receipt shows the wrong currency symbol.",
        ["pdf-receipts"],
        "closed 3 days",
    ),
    ("PDF receipts should also go out for refunds.", ["pdf-receipts"], "closed 3 days"),
    (
        "The public API endpoint docs are missing the pagination params.",
        ["api-docs"],
        "asleep",
    ),
    (
        "Try the GraphQL layer spike again with the new schema.",
        ["new|ask"],
        "closed 20 days: not a place",
    ),
    # --- two thoughts in one -------------------------------------------------
    (
        "Make the reset tokens last 15 minutes. Also the getting-started guide needs a Windows section.",
        ["api-auth|ask", "docs-refresh"],
        "two",
    ),
    (
        "Put the breaking changes first in the release notes. And rebuild the search index tonight.",
        ["release-notes", "schedule"],
        "two, one timed",
    ),
    (
        "The CSV export should quote fields with commas. Someday we should move billing to Stripe.",
        ["csv-polish|ask", "idea"],
        "two, one idea",
    ),
    (
        "@flaky-ci rerun the test. tell docs-refresh to add a FAQ",
        ["flaky-ci", "docs-refresh"],
        "two names",
    ),
    (
        "The dark mode toggle forgets the choice after a reload. It should read the system setting first.",
        ["theme-toggle", "+theme-toggle"],
        "two sentences, one thought",
    ),
    (
        "The getting-started guide is missing the deploy step. It should link to the deploy page.",
        ["docs-refresh", "+docs-refresh"],
        "two sentences, one thought",
    ),
    (
        "Add a /health endpoint to acme-api. Every Friday morning, update the dependencies.",
        ["new", "schedule"],
        "new and a schedule",
    ),
    (
        "The PDF receipt has the wrong logo. Also add a 404 page to the web app.",
        ["pdf-receipts", "new"],
        "closed follow-up and new work",
    ),
    # --- new work ----------------------------------------------------------
    ("Add a /health endpoint to acme-api.", ["new"], "new"),
    ("Set up Sentry error reporting in the web app.", ["new"], "new"),
    ("Write a script that deletes log files older than 30 days.", ["new"], "new"),
    ("Add a 404 page to acme-web.", ["new"], "new"),
    ("Add two-factor login with an authenticator app.", ["new|ask"], "new, near auth"),
    ("Translate the UI into Spanish.", ["new"], "new"),
    ("Add a Dockerfile for local development.", ["new"], "new"),
    ("Show a toast when a file upload fails.", ["new"], "new"),
    ("Create a seed script with 100 fake customers.", ["new"], "new"),
    ("Upgrade React to the latest version in acme-web.", ["new"], "new"),
    ("Add an admin page that lists every customer.", ["new"], "new"),
    ("Add a changelog page to the docs site.", ["new|ask"], "new, near docs"),
    ("Make the login page remember the email address.", ["new|ask"], "new, near auth"),
    # --- ideas ------------------------------------------------------------
    ("Someday we should move billing to Stripe.", ["idea"], "idea"),
    ("Maybe try Bun instead of node for the build.", ["idea"], "idea"),
    (
        "Eventually the search index could use embeddings.",
        ["idea|search-index"],
        "idea near a session",
    ),
    ("At some point let's add dark mode to the emails.", ["idea"], "idea"),
    # --- schedules --------------------------------------------------------
    ("Every Friday morning, update the dependencies.", ["schedule"], "schedule"),
    ("Each morning at 9 check the nightly build.", ["schedule"], "schedule"),
    ("Every weekday at 8am summarise new issues.", ["schedule"], "schedule"),
    ("Tonight, rebuild the search index.", ["schedule"], "once"),
    # --- ambiguous --------------------------------------------------------
    ("fix the CSV export", ["ask"], "two csv sessions"),
    ("the dashboard looks broken", ["ask"], "four dashboard sessions"),
    ("run the tests", ["ask|new"], "no session in particular"),
    ("check the logs", ["ask|new"], "no session in particular"),
    ("the invoices are wrong", ["ask"], "four invoice sessions"),
    (
        "the API docs and the release notes both need the new error format",
        ["ask|api-docs|release-notes"],
        "two sessions in one sentence",
    ),
    (
        "use Redis",
        ["ask|billing-export|worker-schema"],
        "an answer two sessions asked for",
    ),
    ("make it faster", ["ask"], "vague"),
]


def _where(piece: dict) -> str:
    to = piece.get("to")
    if not to and piece.get("ask") == "status":
        # A question about a session opens that session (brief w130).
        return str(piece.get("look") or "")
    if not to:
        return "ask"
    kind = to.get("kind")
    if kind == "session":
        return str(to.get("title") or "")
    return str(kind)


def _kind_of_wrong(got: str, want: List[str]) -> str:
    places = {"new", "idea", "schedule", "ask", "ticket", "remind"}
    want_sessions = [w for w in want if w not in places]
    if got == "new" and want_sessions:
        return "duplicate"
    if got not in places and not want_sessions:
        return "into_session"
    if got not in places and want_sessions:
        return "wrong_session"
    return "other"


def rows_for(pr) -> List[dict]:
    """The rows the router sees: the live ones, plus the recently closed
    ones once the router knows them (:func:`prompt_router.closed_rows`)."""
    rows = [dict(r) for r in FLEET]
    closed = getattr(pr, "closed_rows", None)
    if closed is not None:
        rows += closed(CLOSED, now=NOW)
    return rows


def score(pr) -> Dict[str, object]:
    """Place every case with the model off → the counts and the misses."""
    counts = dict(
        pieces=0,
        right=0,
        asked=0,
        asked_one=0,
        wrong=0,
        wrong_session=0,
        duplicate=0,
        into_session=0,
        other=0,
        split_wrong=0,
    )
    misses: List[str] = []
    rows = rows_for(pr)
    for text, want, note in CASES:
        pieces = pr.split(text, rows, settings={"model": "words"})
        joined = [w for w in want if not w.startswith("+")]
        want = [w.lstrip("+") for w in want]
        if len(pieces) == len(joined) and len(joined) < len(want):
            want = joined
        if len(pieces) != len(want):
            counts["split_wrong"] += 1
            misses.append(
                "SPLIT %r: %d pieces, wanted %d (%s)"
                % (text, len(pieces), len(want), [_where(p) for p in pieces])
            )
        for i, piece in enumerate(pieces):
            counts["pieces"] += 1
            ok = (want[i] if i < len(want) else want[-1]).split("|")
            got = _where(piece)
            if got == "ask":
                counts["asked"] += 1
                if "ask" not in ok:
                    counts["asked_one"] += 1
                misses.append("ASKED %r → held; wanted %s" % (piece["quote"], ok))
                continue
            if got in ok:
                counts["right"] += 1
                continue
            counts["wrong"] += 1
            kind = _kind_of_wrong(got, ok)
            counts[kind] += 1
            misses.append(
                "WRONG(%s) %r → %s; wanted %s (%s)"
                % (kind, piece["quote"], got, ok, piece.get("why"))
            )
    return {"counts": counts, "misses": misses, "messages": len(CASES)}


def report(pr) -> str:
    got = score(pr)
    c = got["counts"]
    lines = [
        "%d messages, %d pieces: %d right by itself, %d asked (%d of them with "
        "one right place), %d WRONG "
        "(%d to another session, %d duplicate new sessions, %d new work into a "
        "session, %d other); %d split differently"
        % (
            got["messages"],
            c["pieces"],
            c["right"],
            c["asked"],
            c["asked_one"],
            c["wrong"],
            c["wrong_session"],
            c["duplicate"],
            c["into_session"],
            c["other"],
            c["split_wrong"],
        )
    ]
    lines += ["  " + m for m in got["misses"]]
    return "\n".join(lines)


if __name__ == "__main__":  # pragma: no cover
    from backend.web.core import prompt_router

    print(report(prompt_router))


#: Held out: written after the router changes were tuned on :data:`CASES`,
#: and scored once, untouched, to see whether the tuning only fits CASES.
HELD_OUT: List[Tuple[str, List[str], str]] = [
    ("the reset link in the email 404s", ["api-auth|ask"], "topic, working"),
    ("@flaky-ci what did you find", ["flaky-ci"], "name"),
    ("ping release-notes: the date is wrong", ["release-notes"], "colon name"),
    (
        "the getting started guide still says npm install instead of npm ci",
        ["docs-refresh"],
        "topic",
    ),
    (
        "Add rate limiting headers to every response.",
        ["ask|new|rate-limit-plan"],
        "near a plan",
    ),
    (
        "Make the invoice PDF use our new logo.",
        ["ask|new|pdf-receipts"],
        "near a closed one",
    ),
    ("The theme toggle flashes white on load.", ["theme-toggle"], "merged follow-up"),
    ("search index: also index customer emails", ["search-index"], "spaced name"),
    ("that's not what I meant", ["ask"], "vague"),
    ("try again", ["ask"], "vague"),
    ("no, the other one", ["ask"], "vague"),
    ("Add a sitemap.xml to acme-web.", ["new"], "new"),
    ("Write unit tests for the money formatting helpers.", ["new"], "new"),
    ("Set up a GitHub Action that runs lint on every push.", ["new"], "new"),
    ("Every Monday at 10, triage the open issues.", ["schedule"], "schedule"),
    ("Maybe one day support SAML login.", ["idea"], "idea"),
    (
        "The monthly usage report should skip test accounts.",
        ["usage-report"],
        "topic, at its limit",
    ),
    ("Quote the CSV fields that contain newlines.", ["csv-polish|ask"], "topic"),
    ("The stats client should send the auth header.", ["worker-api|ask"], "topic"),
    (
        "Drop the legacy_total column in the invoices migration.",
        ["db-migration"],
        "topic",
    ),
    ("PDF receipt: add the VAT number.", ["pdf-receipts"], "closed, colon topic"),
    ("Rewrite the README intro.", ["new|ask"], "new near docs"),
    ("The API docs are wrong about the auth header.", ["api-docs|ask"], "asleep, docs"),
    ("Postgres", ["ask|worker-schema"], "a one-word answer"),
]


def score_set(pr, cases) -> Dict[str, object]:
    """:func:`score` over another list of cases."""
    global CASES
    kept = CASES
    CASES = cases
    try:
        return score(pr)
    finally:
        CASES = kept


#: The lead's own 32 (wave 1.28 round 2, ``dispatch-lead-messages.py``):
#: written by the person who reviews this, unseen while the first round was
#: tuned. Scored first as they came; the second round was tuned with them.
LEAD: List[Tuple[str, List[str], str]] = [
    ("the password reset email goes to spam", ["api-auth"], "topic, working"),
    ("can you also do reset links that work only once", ["api-auth"], "working"),
    (
        "customers with a comma in their name still break the csv",
        ["csv-polish"],
        "topic",
    ),
    (
        "the invoices export should have a column for tax",
        ["billing-export|ask"],
        "waits on you",
    ),
    (
        "yes go ahead with redis",
        ["billing-export|worker-schema|ask"],
        "a yes two prompts offer",
    ),
    ("postgres", ["worker-schema|ask"], "a menu's option"),
    (
        "search results are a day old, does the nightly rebuild run?",
        ["search-index"],
        "topic",
    ),
    ("dark mode doesnt stick when i refresh", ["theme-toggle|ask"], "merged"),
    ("the receipt pdf is missing our logo", ["pdf-receipts"], "closed"),
    ("receipts should go out for refunds too", ["pdf-receipts|ask"], "closed"),
    ("getting started guide should mention windows", ["docs-refresh"], "topic"),
    ("the dashboard cards look squished on my ipad", ["worker-ui"], "working"),
    ("add a login with google button", ["new"], "new"),
    ("our homepage loads really slow, look into it", ["new"], "new"),
    ("make a slack notification when a payment fails", ["new|ask"], "new"),
    (
        "every monday morning check the dependencies for updates",
        ["schedule"],
        "schedule",
    ),
    ("maybe someday we could have a mobile app", ["idea"], "idea"),
    ("looks good, merge it", ["ask"], "vague"),
    ("why is it taking so long", ["ask"], "vague"),
    ("did the migration finish?", ["db-migration|ask"], "offline"),
    ("stop", ["ask"], "vague"),
    ("never mind what i said about the cards", ["worker-ui|ask"], "working"),
    ("write a blog post about the csv export", ["new|ask"], "new, mentions"),
    (
        "the api docs are wrong about the reset endpoint",
        ["api-docs|ask"],
        "asleep",
    ),
    (
        "remind me tomorrow to call the accountant",
        ["remind|schedule|idea|ask"],
        "not work: the person's own list (brief w130)",
    ),
    (
        "rate limiter should be 100 a minute not 60",
        ["rate-limit-plan|ask"],
        "waits on you",
    ),
    ("add tests for the invoice migration", ["db-migration|ask"], "offline"),
    ("the graphql thing we tried, throw it away", ["new|ask"], "closed 20 d ago"),
    ("upgrade react to the latest version", ["new"], "new"),
    ("fix the typo on the pricing page", ["new"], "new"),
    ("the release notes forgot the dark toggle", ["release-notes|ask"], "topic"),
    ("usage numbers for october look wrong", ["usage-report|ask"], "at its limit"),
]


#: Written AFTER round two was tuned, in the owner's style (short, lower
#: case, no names, typos), and scored once as they came. A message a person
#: plainly means for one session lists only that one: a question there is
#: counted as ``asked_one``.
FRESH: List[Tuple[str, List[str], str]] = [
    ("the reset emial link expires too fast", ["api-auth"], "typo, working"),
    ("pasword reset page has no styling", ["api-auth"], "typo, working"),
    ("csv still breaks on names with quotes in them", ["csv-polish"], "topic"),
    ("nightly search rebuild failed again last night", ["search-index"], "topic"),
    ("the flakey dashboard test failed on main again", ["flaky-ci"], "typo"),
    ("release notes need the csv export too", ["release-notes"], "spaced name"),
    ("sqlite", ["worker-schema"], "a menu's option"),
    ("go with postgres i guess", ["worker-schema"], "a menu's option"),
    ("is the db migration done yet", ["db-migration"], "spaced name, offline"),
    (
        "invoice table migration should keep the old ids",
        ["db-migration"],
        "topic, offline",
    ),
    ("the dark toggle icon looks blurry on retina", ["theme-toggle"], "merged"),
    ("api docs should list the error codes", ["api-docs"], "spaced name, asleep"),
    ("the usage query is double counting trials", ["usage-report"], "at its limit"),
    ("dashboard cards need a loading state", ["worker-ui"], "working"),
    ("stats endpoint client should retry on 500", ["worker-api"], "topic"),
    ("add a dark mode to the mobile app", ["new|ask"], "new, mentions"),
    ("make a cli command that exports invoices", ["new|ask"], "new, mentions"),
    ("set up sentry for the frontend", ["new"], "new"),
    ("translate the homepage into french", ["new"], "new"),
    ("every night at 2 back up the database", ["schedule"], "schedule"),
    ("someday itd be cool to have a public status page", ["idea"], "idea"),
    ("ok do it", ["ask"], "vague"),
    ("hmm that doesnt look right", ["ask"], "vague"),
    ("undo that", ["ask"], "vague"),
    ("whats the status", ["ask"], "vague"),
    ("receipt emails should have the order number", ["pdf-receipts"], "closed"),
    ("pdf receipts are blank for free orders", ["pdf-receipts"], "closed"),
    (
        "the getting started guide has a broken link to the install page",
        ["docs-refresh"],
        "topic",
    ),
    ("rate limit should be per user not per key", ["rate-limit-plan"], "waits on you"),
    ("yes", ["ask"], "vague"),
]
