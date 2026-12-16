"""The ``waits`` preview scenario: a To-do list whose items wait on events.

Thirteen to-dos (invented names, sample PR URLs that point nowhere): two
waiting on a PR to merge, one waiting for its PR to be live, one whose PR
went live and now waits for the person to approve its one action, one an
agent already checked and closed (with the evidence on its thread, in
History), four that only a person can do (ask, decide, send, ticket), and
the states the To-do window draws differently: one whose PR was closed
without merging, one whose check couldn't start, one whose check is
running, and one whose words read like a wait (the server suggests one).
No sessions.

The items are written straight into the sandbox's ``todos.json`` (the server
reads it per request): the watcher states (met, approval wanted, checked)
are not something the REST API lets a client set. The preview server runs
with ``MINDFLOCK_TODO_WAITS=0``, so nothing reads the sample PRs.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List

REPO = "https://github.com/example-org/storefront/pull/"


def _items(now: float) -> List[Dict[str, Any]]:
    h = 3600.0
    return [
        {
            "id": "wait01",
            "text": "After it merges, confirm the nightly export finishes in under ten minutes",
            "details": "The export moved to batched reads. Compare the run time in the job log with last week's 24 min.",
            "done": False,
            "source": "agent",
            "session": "export-speedup",
            "pr_url": REPO + "412",
            "created_at": now - 3 * h,
            "wait": {
                "on": "pr_merged",
                "pr_url": REPO + "412",
                "state": "waiting",
                "since": now - 3 * h,
            },
        },
        {
            "id": "wait02",
            "text": "Check the search index picks up new listings once its PR merges",
            "done": False,
            "source": "agent",
            "session": "search-reindex",
            "pr_url": REPO + "418",
            "created_at": now - 2 * h,
            "wait": {
                "on": "pr_merged",
                "pr_url": REPO + "418",
                "state": "waiting",
                "since": now - 2 * h,
            },
        },
        {
            "id": "wait03",
            "text": "After it ships to production, purge the stale preview images so the CDN refetches them",
            "done": False,
            "source": "agent",
            "session": "image-pipeline",
            "pr_url": REPO + "405",
            "created_at": now - 5 * h,
            "wait": {
                "on": "live",
                "pr_url": REPO + "405",
                "delay_min": 15,
                "state": "waiting",
                "since": now - 5 * h,
            },
            "approval": {"what": "purge the stale preview images on production"},
        },
        {
            "id": "wait04",
            "text": "Publish the new pricing rules once the deploy is live",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "session": "pricing-rules",
            "pr_url": REPO + "398",
            "created_at": now - 26 * h,
            "wait": {
                "on": "live",
                "pr_url": REPO + "398",
                "state": "met",
                "since": now - 26 * h,
                "met_at": now - 40 * 60,
                "seen": "PR #398 merged 14:02, live from 14:07",
            },
            "approval": {"what": "publish the pricing rules to production"},
            "thread": [
                {
                    "role": "agent",
                    "kind": "check",
                    "at": now - 40 * 60,
                    "text": "Ready: PR #398 merged 14:02, live from 14:07. "
                    "Approve to have an agent publish the pricing rules to production.",
                }
            ],
        },
        {
            "id": "wait05",
            "text": "After it merges and runs a few cycles, do the maintenance jobs fire on schedule",
            "done": True,
            "done_at": now - 50 * 60,
            "source": "agent",
            "session": "cron-schedules",
            "pr_url": REPO + "390",
            "created_at": now - 30 * h,
            "wait": {
                "on": "live",
                "pr_url": REPO + "390",
                "delay_min": 120,
                "state": "met",
                "since": now - 30 * h,
                "met_at": now - 3 * h,
                "seen": "PR #390 merged 09:12, live from 11:12",
            },
            "check": {
                "session": "check-maintenance-jobs",
                "state": "done",
                "how": "new",
                "at": now - 3 * h,
                "reported_at": now - 50 * 60,
            },
            "thread": [
                {
                    "role": "you",
                    "kind": "check",
                    "at": now - 3 * h,
                    "text": "It happened, so an agent checks this: started check-maintenance-jobs.",
                },
                {
                    "role": "agent",
                    "kind": "check",
                    "from": "check-maintenance-jobs",
                    "at": now - 50 * 60,
                    "text": "Checked: all three maintenance jobs fired on schedule "
                    "(11:30, 12:30, 13:30 in the scheduler log, lines 2211-2240), "
                    "each finished in under a minute, no misses or retries.",
                },
            ],
        },
        {
            "id": "wait06",
            "text": "Ask Priya: which billing email subject line reads better",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "session": "billing-emails",
            "created_at": now - 4 * h,
        },
        {
            "id": "wait07",
            "text": "Decide: should the support bot sign its replies",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "session": "support-bot",
            "created_at": now - 6 * h,
        },
        {
            "id": "wait08",
            "text": "Send Theo the onboarding checklist draft",
            "done": False,
            "created_at": now - 7 * h,
        },
        {
            "id": "wait09",
            "text": "Ticket the top three refund reasons",
            "done": False,
            "created_at": now - 8 * h,
        },
        {
            "id": "wait10",
            "text": "After its PR merges, check the receipts page shows the new tax line",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "session": "receipts-tax",
            "pr_url": REPO + "421",
            "created_at": now - 9 * h,
            "wait": {
                "on": "pr_merged",
                "pr_url": REPO + "421",
                "state": "waiting",
                "since": now - 9 * h,
                "error": "closed without merging",
                "error_since": now - 3 * h,
                # Handed to the person (store.handled: a flagged wait is
                # theirs, under For you with the error as its reason).
                "flagged_at": now - 3 * h,
            },
            "thread": [
                {
                    "role": "agent",
                    "kind": "check",
                    "at": now - 2 * h,
                    "text": "Still waiting: the PR was closed without merging. It needs you.",
                }
            ],
        },
        {
            "id": "wait11",
            "text": "Confirm the weekly digest email goes out once it is live",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "pr_url": REPO + "402",
            "created_at": now - 20 * h,
            "wait": {
                "on": "live",
                "pr_url": REPO + "402",
                "delay_min": 15,
                "state": "met",
                "since": now - 20 * h,
                "met_at": now - 90 * 60,
                "seen": "PR #402 merged 10:20, live from 10:35",
            },
            "check": {
                "session": "",
                "state": "stopped",
                "at": now - 90 * 60,
                "reported_at": now - 90 * 60,
                "error": "no folder to start a session in",
            },
            "thread": [
                {
                    "role": "agent",
                    "kind": "check",
                    "at": now - 90 * 60,
                    "text": "Couldn't start the check: no folder to start a session in. It needs you.",
                }
            ],
        },
        {
            "id": "wait12",
            "text": "Check the sitemap lists the new category pages after it merges",
            "done": False,
            "source": "agent",
            "session": "sitemap-categories",
            "pr_url": REPO + "427",
            "created_at": now - 10 * h,
            "wait": {
                "on": "pr_merged",
                "pr_url": REPO + "427",
                "state": "met",
                "since": now - 10 * h,
                "met_at": now - 6 * 60,
                "seen": "PR #427 merged 13:58",
            },
            "check": {
                "session": "check-sitemap",
                "state": "working",
                "how": "new",
                "at": now - 6 * 60,
            },
        },
        {
            "id": "wait13",
            "text": "Once its PR merges, confirm the coupon field accepts lowercase codes",
            "done": False,
            "source": "agent",
            "session": "coupon-case",
            "pr_url": REPO + "433",
            "created_at": now - 11 * h,
        },
        {
            # A PR closed without merging on a to-do whose one action still
            # waits for the person's approval: under For you with the
            # reason, answered like the card (Approve now… / I'll do it
            # myself / Not needed), never a plain agent check.
            "id": "wait14",
            "text": "After it merges, turn on the new checkout for all customers",
            "done": False,
            "kind": "needs_you",
            "source": "agent",
            "session": "checkout-v2",
            "pr_url": REPO + "436",
            "created_at": now - 12 * h,
            "wait": {
                "on": "pr_merged",
                "pr_url": REPO + "436",
                "state": "waiting",
                "since": now - 12 * h,
                "error": "closed without merging",
                "error_since": now - 2 * h,
                "flagged_at": now - 2 * h,
            },
            "approval": {"what": "turn on the new checkout for all customers"},
        },
    ]


def register(scenarios) -> None:
    scenarios.SCENARIOS["waits"] = {
        "summary": "To-dos that wait on events (view #todo): two waiting on a "
        "PR, one waiting for live, one ready and waiting for your approval, "
        "one an agent checked and closed, four only you can do, a PR closed "
        "unmerged, a check that couldn't start, a check running, one the "
        "server suggests a wait for, and a closed PR whose action still "
        "waits for your approval.",
        "sessions": [],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "waits": True,
    }
    base = scenarios.seed

    def seed(sb, name):
        made = base(sb, name)
        if scenarios.get(name).get("waits"):
            path = sb.home / ".mindflock-assistant" / "todos.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(_items(time.time()), indent=2) + "\n", encoding="utf-8"
            )
            made["todos"] = len(_items(0))
        return made

    scenarios.seed = seed
