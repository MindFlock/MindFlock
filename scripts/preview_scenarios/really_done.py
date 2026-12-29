"""The ``really-done`` preview scenario (wave 1.28, ``core.work_open``).

Open work in every stage, plus one project to ask about:

* ``api-auth`` (acme-api, open, working): **building**
* ``billing-export`` (acme-api, open): merged, **deploy** (30 minutes left)
* ``rate-limits`` (acme-api, closed): merged, the check needs you: **you**
* ``search-index`` (acme-api, open): merged, **checking** live
* ``webhook-retry`` (acme-api, closed): **failed** live check
* ``invoice-pdf`` (acme-api, closed): checked live, it works: **done**
  (only with ``?done=1``)
* ``docs-refresh`` (acme-web, open): merged in a project nobody set up:
  done "Merged", and acme-web is the project to ask about

acme-api runs at ``https://api.acme.test`` (its Verify settings, environment
``live``: ``production: runs``, ready after 30 minutes). The store is written
straight into the scratch home after the sessions are up, keyed by their
lineage ids. Neither repository has a GitHub remote, so both are keyed by
their paths (``test_plans.settings_key``).

The ``really-done-trip`` scenario is one whole trip with the stub agent:
``trip-export`` (acme-api, idle, its work committed) and nothing seeded.
Merge its branch into acme-api's main by hand; the driver finds the merge
by ancestry, the deploy is seen at once (0 minutes), the live check starts
in the session; write its ``.mindflock_verify.json`` (the stub agent cannot)
and the work is done.
"""

from __future__ import annotations

import json
import os
import time


def repo_key(sb, name: str) -> str:
    """A sandbox repository's settings key: its path (no GitHub remote)."""
    return os.path.realpath(str(sb.repos_dir / name))


def _settings(scenarios, minutes: int = 30):
    def prepare(sb) -> None:
        scenarios.write_settings(
            sb,
            {
                "repository": {
                    "verify_repo_settings": {
                        repo_key(sb, "acme-api"): {
                            "environments": [
                                {
                                    "name": "live",
                                    "reach": "https://api.acme.test",
                                    "branch": "",
                                    "deploy_minutes": minutes,
                                    "production": "runs",
                                    "ready": "minutes",
                                }
                            ]
                        }
                    }
                }
            },
        )

    return prepare


def _item(iid, title, task, repo, branch, now, **more) -> dict:
    out = {
        "id": iid,
        "title": title,
        "task": task,
        "repo": repo,
        "project": repo,
        "slug": repo,
        "repo_root": "",
        "branch": branch,
        "device": "",
        "pr_url": "",
        "created_at": now - 6 * 3600,
        "seen_at": now,
        "merged_at": 0.0,
        "session_open": False,
        "deploy": {},
        "check": {},
        "answer": {},
    }
    out.update(more)
    return out


#: The stage each seeded item is in (stored, so ``since`` is kept).
STAGE_OF = {
    "api-auth": "building",
    "billing-export": "deploy",
    "rate-limits": "you",
    "search-index": "checking",
    "webhook-retry": "failed",
    "invoice-pdf": "done",
    "docs-refresh": "done",
}


def items(lineage: dict, now: float) -> dict:
    """The store's items; ``lineage`` maps a seeded session's title to its
    lineage id (a missing one gets a made-up id: the session reads as
    closed)."""
    h = 3600

    def lid(title):
        return lineage.get(title) or "preview-" + title

    gh = "https://github.com/acme/acme-api/pull/"
    rows = [
        _item(
            lid("api-auth"),
            "api-auth",
            "Add a password reset flow to the auth API",
            "acme-api",
            "api-auth",
            now,
            session_open="api-auth" in lineage,
            since=now - 40 * 60,
        ),
        _item(
            lid("billing-export"),
            "billing-export",
            "Export invoices as CSV with a background job",
            "acme-api",
            "billing-export",
            now,
            session_open="billing-export" in lineage,
            pr_url=gh + "212",
            merged_at=now - 5 * 60,
            since=now - 5 * 60,
            merge_sha="9f2c1e0",
        ),
        _item(
            lid("rate-limits"),
            "rate-limits",
            "Limit login attempts to five a minute per address",
            "acme-api",
            "rate-limits",
            now,
            pr_url=gh + "208",
            merged_at=now - 3 * h,
            since=now - 50 * 60,
            deploy={"seen_at": now - 2 * h},
            check={
                "plan": "rate-limits",
                "state": "needs_you",
                "detail": "One step needs you: sign in on the live site and "
                "try a wrong password six times.",
                "evidence": "Checked https://api.acme.test/health: 200, "
                "version 4b1d2aa. POST /login with a bad password five times: "
                "401 each time. The sixth try needs a real account, so it is "
                "yours.",
            },
        ),
        _item(
            lid("search-index"),
            "search-index",
            "Rebuild the search index nightly",
            "acme-api",
            "search-index",
            now,
            session_open="search-index" in lineage,
            pr_url=gh + "210",
            merged_at=now - 50 * 60,
            since=now - 4 * 60,
            deploy={"seen_at": now - 10 * 60},
            check={"plan": "search-index", "state": "running", "started_at": now - 240},
        ),
        _item(
            lid("webhook-retry"),
            "webhook-retry",
            "Retry failed webhooks with backoff",
            "acme-api",
            "webhook-retry",
            now,
            pr_url=gh + "205",
            merged_at=now - 5 * h,
            since=now - 3 * h,
            deploy={"seen_at": now - 4 * h},
            check={
                "plan": "webhook-retry",
                "state": "failed",
                "detail": "Retries never start: the queue worker is not "
                "running on the live server.",
                "evidence": "GET https://api.acme.test/admin/queues answered "
                "workers: 0. A test webhook to a dead address stayed in "
                "'failed' for 10 minutes with no retry.",
            },
        ),
        _item(
            lid("invoice-pdf"),
            "invoice-pdf",
            "Attach a PDF to each invoice email",
            "acme-api",
            "invoice-pdf",
            now,
            pr_url=gh + "201",
            merged_at=now - 26 * h,
            since=now - 20 * h,
            done_at=now - 20 * h,
            deploy={"seen_at": now - 25 * h},
            check={
                "plan": "invoice-pdf",
                "state": "passed",
                "detail": "All 3 steps passed.",
                "evidence": "Sent a test invoice to the preview inbox: the PDF "
                "was attached and opened; the total matched.",
            },
        ),
        _item(
            lid("docs-refresh"),
            "docs-refresh",
            "Refresh the getting-started guide",
            "acme-web",
            "docs-refresh",
            now,
            session_open="docs-refresh" in lineage,
            merged_at=now - 20 * 60,
            since=now - 20 * 60,
        ),
    ]
    for r in rows:
        r["stage"] = STAGE_OF[r["title"]]
    return {r["id"]: r for r in rows}


def _store(scenarios):
    def write(sb, made, repos, log) -> None:
        from mfpreview.sandbox import call

        status, body = call(sb.base_url, "GET", "/api/instances")
        rows = body if isinstance(body, list) else []
        lineage = {
            r.get("title"): r.get("lineage_id")
            for r in rows
            if isinstance(r, dict) and r.get("lineage_id")
        }
        now = time.time()
        seeded = items(lineage, now)
        for item in seeded.values():
            item["slug"] = repo_key(sb, item["repo"])
        data = {
            "version": 1,
            "baseline_at": now - 7 * 24 * 3600,
            "items": seeded,
            "ignored": {},
            "asked": {},
        }
        path = sb.mf_home / "work_open.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.chmod(path, 0o600)
        made["work_open"] = len(data["items"])

    return write


def register(scenarios) -> None:
    scenarios.SCENARIOS["really-done"] = {
        "summary": "Open work in every stage (building, you, deploy, checking, "
        "failed, done) in acme-api, which runs at https://api.acme.test, "
        "and acme-web, merged with nowhere set up: the project to ask about.",
        "sessions": ["api-auth", "billing-export", "search-index", "docs-refresh"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "prepare": _settings(scenarios),
        "after": [_store(scenarios)],
    }
    scenarios.SESSIONS["trip-export"] = {
        "repo": "acme-api",
        "prompt": "Add a CSV export of the audit log",
        "role": {
            "screen": "idle",
            "lines": ["Added GET /audit.csv and its test."],
            "files": {
                "app/audit_csv.py": "def audit_csv(rows):\n    ...\n",
                "tests/test_audit_csv.py": "def test_audit_csv():\n    assert True\n",
            },
            "commit": "CSV export of the audit log",
        },
    }
    scenarios.SCENARIOS["really-done-trip"] = {
        "summary": "One whole trip: trip-export (acme-api, its work committed). "
        "Merge its branch into acme-api's main by hand; acme-api runs at "
        "https://api.acme.test and deploys in 0 minutes, so the live check "
        "starts in the session at the next pass.",
        "sessions": ["trip-export"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "prepare": _settings(scenarios, minutes=0),
    }
