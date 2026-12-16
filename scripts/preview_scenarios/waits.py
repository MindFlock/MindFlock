"""The ``waits`` preview scenario: a To-do list whose items wait on events.

Nine to-dos (invented names, sample PR URLs that point nowhere): two waiting
on a PR to merge, one waiting for its PR to be live, one whose PR went live
and now waits for the person to approve its one action, one an agent
already checked and closed (with the evidence on its thread, in History),
and four that only a person can do (ask, decide, send, ticket). No sessions.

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
    ]


def register(scenarios) -> None:
    scenarios.SCENARIOS["waits"] = {
        "summary": "To-dos that wait on events (view #todo): two waiting on a "
        "PR, one waiting for live, one ready and waiting for your approval, "
        "one an agent checked and closed, four only you can do.",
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
            made["todos"] = 9
        return made

    scenarios.seed = seed
