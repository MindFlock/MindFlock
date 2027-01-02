"""Open work, really done (wave 1.28): ``core.work_open`` (the store, the one
function that decides a stage, the list, the actions, where a project runs),
``core.work_open_driver`` (sync with the rows, the deploy signals, the live
check's answer), ``core.work_open_cards`` (the two cards), the ``live`` route
stop, ``routes/work_open.py``, ``words.row_status`` for merged rows, the away
strip and the MCP ``list_work_open``.

Isolation: the root conftest points ``$MINDFLOCK_WORK_OPEN_FILE``,
``$MINDFLOCK_SETTINGS_FILE`` and ``$MINDFLOCK_TEST_PLANS_FILE`` at tmp.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import words
from backend.config import settings as settings_mod
from backend.web.core import work_open as wo
from backend.web.core import work_open_cards as cards_mod
from backend.web.core import work_open_driver as drv

NOW = 1_800_000_000.0


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _write_settings(blocks: dict) -> None:
    path = Path(os.environ["MINDFLOCK_SETTINGS_FILE"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"repository": {"verify_repo_settings": blocks}}), encoding="utf-8"
    )
    settings_mod.invalidate()


@pytest.fixture(autouse=True)
def _fresh_settings():
    settings_mod.invalidate()
    yield
    settings_mod.invalidate()


def _runs(slug="acme", ready="minutes", minutes=30, url=""):
    env = {
        "name": "live",
        "reach": "https://acme.test",
        "deploy_minutes": minutes,
        "production": "runs",
        "ready": ready,
    }
    if url:
        env["version_url"] = url
    _write_settings({slug: {"environments": [env]}})


def _item(iid="L1", **more) -> dict:
    out = {
        "id": iid,
        "title": "t-" + iid,
        "task": "do it",
        "repo": "acme",
        "project": "acme",
        "slug": "acme",
        "branch": "b-" + iid,
        "merged_at": 0.0,
        "session_open": True,
        "deploy": {},
        "check": {},
        "answer": {},
    }
    out.update(more)
    return out


def _put(*items, **top) -> None:
    def apply(data):
        data["baseline_at"] = NOW - 100
        for it in items:
            data["items"][it["id"]] = dict(it)
        data.update(top)

    wo.mutate(apply)


def _row(lid="L1", title=None, **more) -> dict:
    out = {
        "title": title or "t-" + lid,
        "lineage_id": lid,
        "branch": "b-" + lid,
        "repo": "acme",
        "task": "do it",
        "status": "Running",
        "git_repo": True,
    }
    out.update(more)
    return out


RUNS = {"kind": "runs", "ready": "minutes", "minutes": 30, "where": "x"}


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_store_is_0600_atomic_and_survives_a_reload():
    _put(_item("A"))
    path = wo.store_path()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    # Read back from disk (a restart reads the same file).
    assert wo.read()["items"]["A"]["title"] == "t-A"
    assert not [p for p in os.listdir(os.path.dirname(path)) if p.endswith(".tmp")]


def test_a_broken_store_is_set_aside_never_fatal():
    path = wo.store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_text("{not json", encoding="utf-8")
    assert wo.read()["items"] == {}
    left = os.listdir(os.path.dirname(path))
    assert any(p.startswith("work_open.json.corrupt-") for p in left)
    # And it works again afterwards.
    _put(_item("B"))
    assert "B" in wo.read()["items"]
    assert wo.listing(rows=[])["items"][0]["id"] == "B"


# --------------------------------------------------------------------------- #
# decide(): the one function
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "item, prod, stage, line",
    [
        (_item(), RUNS, "building", wo.LINE_NOT_MERGED),
        (_item(session_open=False), RUNS, "building", wo.LINE_NOT_MERGED),
        # Nobody said where it runs: merged, not done (day-two audit).
        (_item(merged_at=NOW), {}, "you", wo.LINE_MERGED),
        (_item(merged_at=NOW), {"answered": True}, "done", wo.LINE_MERGED_NOT_NOW),
        (_item(merged_at=NOW), {"kind": "nothing"}, "done", wo.LINE_MERGED),
        (_item(merged_at=NOW), {"kind": "later"}, "done", wo.LINE_MERGED_NOT_NOW),
        (_item(merged_at=NOW), RUNS, "deploy", wo.LINE_DEPLOY),
        (
            _item(merged_at=NOW, deploy={"seen_at": NOW}),
            RUNS,
            "deploy",
            wo.LINE_NOT_CHECKED,
        ),
        (
            _item(merged_at=NOW, deploy={"seen_at": NOW}, check={"state": "running"}),
            RUNS,
            "checking",
            wo.LINE_CHECKING,
        ),
        (
            _item(merged_at=NOW, check={"state": "needs_you"}),
            RUNS,
            "you",
            wo.LINE_ASK_LIVE,
        ),
        (
            _item(
                merged_at=NOW,
                check={"state": "unchecked", "detail": "No live check ran: no repo."},
            ),
            RUNS,
            "you",
            "No live check ran: no repo",
        ),
        (
            _item(merged_at=NOW, check={"state": "passed"}),
            RUNS,
            "done",
            wo.LINE_WORKS,
        ),
        (
            _item(merged_at=NOW, check={"state": "failed", "detail": "the page 500s"}),
            RUNS,
            "failed",
            "Live check failed: the page 500s",
        ),
        (
            _item(merged_at=NOW, deploy={"failed": "deploy-prod failed"}),
            RUNS,
            "failed",
            "Deploy failed: deploy-prod failed",
        ),
        (
            _item(merged_at=NOW, answer={"op": "works"}),
            RUNS,
            "done",
            wo.LINE_WORKS,
        ),
        (
            _item(merged_at=NOW, answer={"op": "wrong", "note": "totals are off"}),
            RUNS,
            "building",
            "Sent back: totals are off",
        ),
        (_item(merged_at=NOW, set_aside_at=NOW), RUNS, "done", wo.LINE_SET_ASIDE),
        (_item(set_aside_at=NOW), RUNS, "done", wo.LINE_SET_ASIDE),
    ],
)
def test_decide(item, prod, stage, line):
    got = wo.decide(item, prod, None, NOW)
    assert (got["stage"], got["line"]) == (stage, line)
    assert got["stage"] in wo.STAGES
    assert "\u2014" not in got["line"] and "\u2014" not in got["why"]


def test_decide_reads_the_open_session():
    working = _row(activity="working", status="Running")
    asks = _row(asking={"kind": "question", "text": "Which one?"})
    # A row whose agent works: building with its own line.
    got = wo.decide(_item(), RUNS, {"title": "x", "status": "Running"}, NOW)
    assert got["stage"] == "building"
    # A merged item whose person said wrong, while its agent fixes it.
    item = _item(merged_at=NOW, answer={"op": "wrong", "note": "fix totals"})
    for row in (working, asks):
        assert wo.decide(item, RUNS, row, NOW)["stage"] in ("building", "failed")


def test_minutes_deploy_says_how_long_is_left():
    got = wo.decide(_item(merged_at=NOW - 600), RUNS, None, NOW)
    assert got["why"] == "Waiting 20 more minutes for the deploy"


# --------------------------------------------------------------------------- #
# The list
# --------------------------------------------------------------------------- #
def test_listing_has_the_contract_shape_and_hides_done():
    _runs()
    _put(
        _item("A"),
        _item("B", merged_at=NOW),
        _item("C", merged_at=NOW, check={"state": "passed"}),
        _item("D", merged_at=NOW, check={"state": "failed", "detail": "bad"}),
    )
    got = wo.listing(rows=[])
    assert set(got) == {"items", "counts", "ask_project", "set_aside"}
    assert set(got["counts"]) == {
        "building",
        "you",
        "deploy",
        "checking",
        "failed",
        "old",
    }
    keys = {
        "id",
        "title",
        "task",
        "repo",
        "project",
        "branch",
        "device",
        "pr_url",
        "stage",
        "since",
        "line",
        "why",
        "merged",
        "session_open",
        "evidence",
        "check_id",
        "card_id",
        "actions",
        "wait_text",
        "old",
    }
    for it in got["items"]:
        assert set(it) == keys
        assert set(it["actions"]) <= set(wo.ACTIONS)
    assert {i["id"] for i in got["items"]} == {"A", "B", "D"}
    assert got["counts"] == {
        "building": 1,
        "you": 0,
        "deploy": 1,
        "checking": 0,
        "failed": 1,
        "old": 0,
    }
    done = wo.listing(rows=[], with_done=True)
    assert {i["id"] for i in done["items"]} == {"A", "B", "C", "D"}


def test_since_is_when_it_entered_its_stage():
    _runs()
    _put(_item("A", merged_at=NOW, stage="deploy", since=NOW - 500))
    assert wo.listing(rows=[], now=NOW)["items"][0]["since"] == NOW - 500
    wo.mutate(lambda d: d["items"]["A"].update(check={"state": "running"}))
    first = wo.listing(rows=[], now=NOW + 10)["items"][0]
    assert first["stage"] == "checking" and first["since"] == NOW + 10
    # Stamped: a later read keeps it.
    assert wo.listing(rows=[], now=NOW + 99)["items"][0]["since"] == NOW + 10


def test_ask_project_once_per_project_after_its_first_merge():
    _put(_item("A", slug="web", project="web"), _item("B", slug="api", merged_at=NOW))
    assert wo.listing(rows=[])["ask_project"] == [
        {"slug": "api", "project": "acme", "times": 0}
    ]
    wo.note_asked("api", "nothing")
    assert wo.listing(rows=[])["ask_project"] == []


def test_not_now_asks_again_after_a_merge_a_week_later_three_times_at_most():
    t0 = NOW
    _put(_item("B", slug="api", merged_at=t0))

    def answer_later(at):
        def apply(data):
            prev = data.get("asked", {}).get("api") or {"times": 0}
            data.setdefault("asked", {})["api"] = {
                "at": at,
                "times": prev["times"] + 1,
                "answer": "later",
            }

        wo.mutate(apply)

    answer_later(t0 + 10)
    data = wo.read()
    assert wo.ask_projects(data, {}, t0 + 20) == []
    # A merge sooner than a week after "Not now": still not asked.
    _put(_item("C", slug="api", merged_at=t0 + 3 * 86400))
    assert wo.ask_projects(wo.read(), {}, t0 + 4 * 86400) == []
    # The next merge a week on: asked again (a new card: its id has the count).
    _put(_item("D", slug="api", merged_at=t0 + 8 * 86400))
    again = wo.ask_projects(wo.read(), {}, t0 + 8 * 86400)
    assert [a["slug"] for a in again] == ["api"] and again[0]["times"] == 1
    answer_later(t0 + 9 * 86400)
    _put(_item("E", slug="api", merged_at=t0 + 17 * 86400))
    assert wo.ask_projects(wo.read(), {}, t0 + 17 * 86400)[0]["times"] == 2
    answer_later(t0 + 18 * 86400)
    # Three times in all: never again.
    _put(_item("F", slug="api", merged_at=t0 + 40 * 86400))
    assert wo.ask_projects(wo.read(), {}, t0 + 40 * 86400) == []


def test_nothing_to_deploy_is_never_asked_again_and_not_now_writes_no_setting():
    _put(_item("B", slug="api", merged_at=NOW))
    wo.set_production(wo.check_production({"slug": "api", "kind": "later"}))
    assert "api" not in (
        settings_mod.load_settings().repository.verify_repo_settings or {}
    )
    assert wo.read()["asked"]["api"]["answer"] == "later"
    wo.set_production(wo.check_production({"slug": "api", "kind": "nothing"}))
    _put(_item("Z", slug="api", merged_at=NOW + 30 * 86400))
    assert wo.ask_projects(wo.read(), None, NOW + 30 * 86400) == []


def test_an_old_asked_record_from_0_24_counts_as_answered():
    _put(_item("B", slug="api", merged_at=NOW + 30 * 86400), asked={"api": NOW})
    assert wo.ask_projects(wo.read(), {}, NOW + 30 * 86400) == []


def test_a_set_up_project_is_not_asked():
    _runs(slug="api")
    _put(_item("B", slug="api", merged_at=NOW))
    assert wo.listing(rows=[])["ask_project"] == []


# --------------------------------------------------------------------------- #
# The person's actions
# --------------------------------------------------------------------------- #
def test_wrong_needs_a_note():
    _put(_item("A", merged_at=NOW))
    with pytest.raises(wo.ActionError) as err:
        wo.act("A", "wrong", "")
    assert err.value.status == 400
    item = wo.act("A", "wrong", "totals are off")
    assert item["answer"] == {
        "op": "wrong",
        "note": "totals are off",
        "at": item["answer"]["at"],
        "sent": False,
    }


def test_set_aside_ends_it_and_reopen_undoes_it():
    _runs()
    _put(_item("A", merged_at=NOW))
    wo.act("A", "set_aside")
    assert wo.listing(rows=[])["items"] == []
    done = wo.listing(rows=[], with_done=True)["items"][0]
    assert done["stage"] == "done" and "reopen" in done["actions"]
    wo.act("A", "reopen")
    assert wo.listing(rows=[])["items"][0]["stage"] == "deploy"


def test_check_now_needs_a_merge_and_unknown_is_404():
    _put(_item("A"))
    with pytest.raises(wo.ActionError) as err:
        wo.act("A", "check_now")
    assert err.value.status == 409
    with pytest.raises(wo.ActionError) as err:
        wo.act("nope", "works")
    assert err.value.status == 404
    with pytest.raises(wo.ActionError):
        wo.act("A", "dance")


def test_work_on_another_computer_is_acted_on_there():
    _put(_item("R", remote={"stage": "deploy", "line": "x"}, device="Mac"))
    with pytest.raises(wo.ActionError) as err:
        wo.act("R", "works")
    assert err.value.status == 409


# --------------------------------------------------------------------------- #
# Where a project runs: the Verify settings, environment live
# --------------------------------------------------------------------------- #
def test_check_production():
    ok = wo.check_production(
        {"slug": "Acme/App", "kind": "runs", "where": "https://a.test", "minutes": 5}
    )
    assert ok["slug"] == "acme/app" and ok["ready"] == "minutes"
    for bad in (
        {"kind": "runs"},
        {"slug": "a", "kind": "maybe"},
        {"slug": "a", "kind": "runs"},  # no where
        {"slug": "a", "kind": "runs", "where": "x", "ready": "url"},  # no url
        {"slug": "a", "kind": "runs", "where": "x", "minutes": 99999},
        {"slug": "a", "kind": "runs", "where": "x", "ready": "soon"},
    ):
        with pytest.raises(wo.BadProduction):
            wo.check_production(bad)
    assert wo.check_production({"slug": "a", "kind": "nothing"})["kind"] == "nothing"


def test_set_production_lands_in_the_verify_settings_live_environment():
    _write_settings(
        {
            "acme/app": {
                "target": "keep me",
                "environments": [
                    {"name": "staging", "reach": "s.test"},
                    {"name": "live", "reach": "old", "branch": "main"},
                ],
            }
        }
    )
    prod = wo.set_production(
        wo.check_production(
            {
                "slug": "acme/app",
                "kind": "runs",
                "where": "https://app.test",
                "ready": "url",
                "version_url": "https://app.test/version",
            }
        )
    )
    assert prod == {
        "kind": "runs",
        "where": "https://app.test",
        "ready": "url",
        "minutes": 0,
        "version_url": "https://app.test/version",
        "deploy_name": "",
    }
    block = settings_mod.load_settings().repository.verify_repo_settings["acme/app"]
    assert block["target"] == "keep me"
    names = [e["name"] for e in block["environments"]]
    assert names == ["live", "staging"]
    live = block["environments"][0]
    assert live["branch"] == "main" and live["production"] == "runs"
    # Answered: the project is not asked again.
    assert wo.read()["asked"]["acme/app"]["answer"] == "runs"


def test_the_settings_keep_production_only_on_live():
    envs = settings_mod._verify_environments(
        [
            {"name": "live", "production": "runs", "ready": "github"},
            {"name": "staging", "production": "runs", "ready": "url"},
            {"name": "qa", "production": "sometimes"},
        ]
    )
    assert envs[0]["production"] == "runs" and envs[0]["ready"] == "github"
    assert "production" not in envs[1] and "ready" not in envs[1]
    assert "production" not in envs[2]
    bad = settings_mod._verify_environments(
        [{"name": "live", "production": "nope", "version_url": "ftp://x"}]
    )
    assert "production" not in bad[0] and "version_url" not in bad[0]


# --------------------------------------------------------------------------- #
# Rows: work on /api/instances, the row's state
# --------------------------------------------------------------------------- #
def test_overlay_puts_work_on_this_computers_rows():
    _runs()
    _put(_item("A", merged_at=NOW))
    rows = [
        _row("A", pr_merged=True),
        _row("Z"),
        _row("R", device="Mac", work={"x": 1}),
    ]
    wo.overlay(rows)
    assert rows[0]["work"] == {
        "id": "A",
        "stage": "deploy",
        "line": wo.LINE_DEPLOY,
        "merged": True,
    }
    assert rows[1]["work"] is None
    assert rows[2]["work"] == {"x": 1}  # another computer's own say


def test_a_merged_row_not_done_waits_failed_is_failed_landed_only_when_done():
    base = {"title": "t", "status": "Ready", "pr_merged": True}
    assert words.row_status(base)["state"] == "landed"
    waiting = dict(base, work={"id": "A", "stage": "deploy", "line": wo.LINE_DEPLOY})
    assert words.row_status(waiting) == {
        "state": "waiting",
        "needs_you": False,
        "line": wo.LINE_DEPLOY,
        "merged": True,  # the CLI says "merged" for it
    }
    failed = dict(
        base, work={"id": "A", "stage": "failed", "line": "Live check failed: x"}
    )
    assert words.row_status(failed)["state"] == "failed"
    assert words.row_status(failed)["line"] == "Live check failed: x"
    done = dict(base, work={"id": "A", "stage": "done", "line": wo.LINE_WORKS})
    assert words.row_status(done)["state"] == "landed"


# --------------------------------------------------------------------------- #
# The driver: sync with the rows
# --------------------------------------------------------------------------- #
def test_first_sync_is_the_baseline_merged_before_the_update_is_never_listed():
    drv.sync([_row("OLD", pr_merged=True), _row("NEW")], NOW, roots={})
    data = wo.read()
    assert "OLD" in data["ignored"] and "OLD" not in data["items"]
    assert "NEW" in data["items"] and data["baseline_at"] == NOW
    # A row saying merged only asks the driver to look (the real merge time
    # is the driver's to find, never the moment a row said so).
    drv.sync(
        [_row("NEW", pr_merged=True), _row("OLD", pr_merged=True)], NOW + 5, roots={}
    )
    data = wo.read()
    assert data["items"]["NEW"]["merge_hint_at"] == NOW + 5
    assert data["items"]["NEW"]["merged_at"] == 0.0
    assert "OLD" not in data["items"]


def test_work_stays_when_its_session_closes_and_comes_back_by_lineage():
    drv.sync([_row("A")], NOW, roots={})
    drv.sync([], NOW + 1, roots={})
    item = wo.read()["items"]["A"]
    assert item["session_open"] is False and item["closed_at"] == NOW + 1
    listed = wo.listing(rows=[])["items"]
    assert [i["id"] for i in listed] == ["A"]
    # Renamed and back: still one item, the new title.
    drv.sync([_row("A", title="renamed")], NOW + 2, roots={})
    data = wo.read()["items"]
    assert list(data) == ["A"] and data["A"]["title"] == "renamed"


def test_work_on_another_computer_is_listed_once_with_its_name():
    drv.sync([_row("A")], NOW, roots={})
    # It moved: the row is now on "Mac", carrying its stage there.
    remote = _row(
        "A",
        title="Mac::t-A",
        device="Mac",
        work={"id": "A", "stage": "checking", "line": wo.LINE_CHECKING},
    )
    drv.sync([remote], NOW + 1, roots={})
    listed = wo.listing(rows=[remote])["items"]
    assert len(listed) == 1
    assert listed[0]["device"] == "Mac" and listed[0]["title"] == "t-A"
    assert listed[0]["stage"] == "checking" and listed[0]["actions"] == ["open"]
    # A copy still arriving here while the original runs there: here wins.
    drv.sync([_row("A"), remote], NOW + 2, roots={})
    assert wo.read()["items"]["A"]["device"] == ""


def test_quiet_checkers_and_branchless_sessions_are_not_work():
    drv.sync(
        [_row("Q", quiet="live_check"), _row("N", branch=""), _row("P", pending=True)],
        NOW,
        roots={},
    )
    assert wo.read()["items"] == {}


def test_another_pull_request_is_asked_afresh():
    drv.sync([_row("A", pr_url="https://github.com/a/b/pull/1")], NOW, roots={})
    wo.mutate(lambda d: d["items"]["A"].update(pr_state="closed", pr_closed_at=NOW))
    drv.sync([_row("A", pr_url="https://github.com/a/b/pull/2")], NOW + 2, roots={})
    item = wo.read()["items"]["A"]
    assert item["pr_url"].endswith("/2") and item["pr_state"] == ""
    assert item["merge_hint_at"] == NOW + 2


def test_closed_work_that_never_merged_is_kept_and_says_how_long():
    drv.sync([_row("A")], NOW, roots={})
    drv.sync([], NOW + 1, roots={})
    # Forty days on, a pass: still there, saying its age.
    drv.sync([], NOW + 40 * 86400, roots={})
    assert "A" in wo.read()["items"]
    got = wo.decide(wo.read()["items"]["A"], RUNS, None, NOW + 40 * 86400)
    assert got["line"] == "Not merged yet, open 40 days"
    assert got["stage"] == "building"


# --------------------------------------------------------------------------- #
# The driver: the deploy
# --------------------------------------------------------------------------- #
def test_minutes_deploy_is_seen_only_once_the_minutes_passed():
    item = _item(merged_at=NOW)
    prod = {"ready": "minutes", "minutes": 10}
    assert asyncio.run(drv.deploy_signal(item, prod, NOW + 60))[0] == "waiting"
    assert asyncio.run(drv.deploy_signal(item, prod, NOW + 601))[0] == "seen"


def test_github_and_url_need_the_merged_commit():
    for ready in ("github", "url"):
        got = asyncio.run(
            drv.deploy_signal(_item(merged_at=NOW), {"ready": ready}, NOW)
        )
        assert got == ("waiting", "the merged commit is not known yet")


def test_github_deploy_reads_deployments_then_workflows(monkeypatch):
    answers = {}

    async def fake(path):
        for key, val in answers.items():
            if path.startswith(key):
                return val
        return 404, {}

    monkeypatch.setattr(drv, "_github", fake)
    drv._CONTAINS.clear()
    sha = "abc1234"
    answers = {
        "/repos/a/b/deployments?": (
            200,
            [{"id": 7, "environment": "production", "sha": sha + "ff"}],
        ),
        "/repos/a/b/deployments/7/statuses": (200, [{"state": "success"}]),
    }
    assert asyncio.run(drv.github_deploy("a/b", sha))[0] == "seen"
    answers["/repos/a/b/deployments/7/statuses"] = (
        200,
        [{"state": "failure", "description": "health check"}],
    )
    got = asyncio.run(drv.github_deploy("a/b", sha))
    assert got == ("failed", "production failed: health check")
    run = {"name": "Deploy", "head_sha": sha, "created_at": "2027-01-01T00:00:00Z"}
    answers = {
        "/repos/a/b/deployments?": (200, []),
        "/repos/a/b/actions/runs": (
            200,
            {"workflow_runs": [dict(run, status="completed", conclusion="success")]},
        ),
    }
    seen = asyncio.run(drv.github_deploy("a/b", sha))
    assert seen[0] == "seen" and "believed: Deploy" in seen[1]
    answers["/repos/a/b/actions/runs"] = (
        200,
        {"workflow_runs": [dict(run, status="in_progress")]},
    )
    assert asyncio.run(drv.github_deploy("a/b", sha))[0] == "waiting"
    answers["/repos/a/b/actions/runs"] = (
        200,
        {"workflow_runs": [dict(run, status="completed", conclusion="failure")]},
    )
    assert asyncio.run(drv.github_deploy("a/b", sha)) == (
        "failed",
        "Deploy for abc1234 failed (believed: Deploy)",
    )
    # Ordinary CI finishing is not a deploy.
    answers["/repos/a/b/actions/runs"] = (
        200,
        {
            "workflow_runs": [
                dict(run, name="CI", status="completed", conclusion="success")
            ]
        },
    )
    got = asyncio.run(drv.github_deploy("a/b", sha))
    assert got[0] == "waiting" and "deploy, release or publish" in got[1]
    # ...unless the project named it.
    assert asyncio.run(drv.github_deploy("a/b", sha, deploy_name="CI"))[0] == "seen"


def test_shows_commit():
    sha = "4b1d2aa9c0ffee0000000000000000000000abcd"
    assert drv.shows_commit('{"version": "4b1d2aa"}', sha)
    assert drv.shows_commit("deployed " + sha, sha)
    assert not drv.shows_commit('{"version": "9f9f9f9"}', sha)
    assert not drv.shows_commit("4b1d2aa", "4b1")


class _Version(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/away":
            self.send_response(302)
            self.send_header(
                "Location", "http://localhost:%d/version" % self.server.server_port
            )
            self.end_headers()
            return
        body = b'{"commit": "4b1d2aa"}' + b" " * 200000
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):  # noqa: D401
        pass


def test_version_address_fetch_is_guarded():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Version)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        port = srv.server_port
        # The person typed a private address: allowed, size capped.
        status, text = drv.fetch_version("http://127.0.0.1:%d/version" % port)
        assert status == 200 and "4b1d2aa" in text
        assert len(text) <= drv.URL_MAX_BYTES
        # A redirect to a private address nobody typed: refused.
        status, why = drv.fetch_version("http://127.0.0.1:%d/away" % port)
        assert status == 0 and "not allowed" in why
    finally:
        srv.shutdown()
    assert drv.fetch_version("file:///etc/passwd")[0] == 0


# --------------------------------------------------------------------------- #
# The driver: the live check's answer
# --------------------------------------------------------------------------- #
def _plan(outcome, results, steps=None):
    steps = steps or [
        {"id": "s1", "text": "Open the health page", "actor": "agent"},
        {"id": "s2", "text": "Search for an invoice", "actor": "agent"},
    ]
    return {
        "id": "P",
        "state": "done",
        "run_session": "",
        "steps": steps,
        "runs": [
            {
                "at": NOW + 10,
                "outcome": outcome,
                "outcome_at": NOW + 50,
                "results": results,
            }
        ],
    }


def _read(monkeypatch, plan):
    from backend.web.core import test_plans as tp

    monkeypatch.setattr(tp, "get", lambda pid: plan if pid == "P" else None)
    return drv.read_check(
        {"plan": "P", "state": "running", "started_at": NOW}, NOW + 60
    )


def test_every_step_passed_with_evidence_is_done_without_a_card(monkeypatch):
    got = _read(
        monkeypatch,
        _plan(
            "passed",
            {
                "s1": {"result": "pass", "note": "200, version 4b1d2aa"},
                "s2": {"result": "pass", "note": "found INV-12"},
            },
        ),
    )
    assert got["state"] == "passed"
    assert "Passed: Open the health page. 200, version 4b1d2aa" in got["evidence"]


def test_a_step_without_evidence_or_for_a_person_asks(monkeypatch):
    no_note = _plan(
        "passed",
        {"s1": {"result": "pass", "note": ""}, "s2": {"result": "pass", "note": "ok"}},
    )
    assert _read(monkeypatch, no_note)["state"] == "needs_you"
    human = _plan(
        "passed",
        {
            "s1": {"result": "pass", "note": "ok"},
            "s2": {"result": "pass", "note": "ok"},
        },
        steps=[
            {"id": "s1", "text": "a", "actor": "agent"},
            {"id": "s2", "text": "b", "actor": "human"},
        ],
    )
    assert _read(monkeypatch, human)["state"] == "needs_you"


def test_failed_and_running_checks(monkeypatch):
    failed = _plan("failed", {"s1": {"result": "fail", "note": "500"}})
    assert _read(monkeypatch, failed)["state"] == "failed"
    running = _plan("verifying", {})
    running["state"] = "running"
    assert _read(monkeypatch, running)["state"] == "running"


def test_a_check_that_never_started_is_said_plainly(monkeypatch):
    from backend.web.core import test_plans as tp

    plan = {"id": "P", "state": "due", "steps": [], "runs": []}
    monkeypatch.setattr(tp, "get", lambda pid: plan)
    check = {"plan": "P", "state": "running", "started_at": NOW}
    assert drv.read_check(check, NOW + 60) == check
    late = drv.read_check(check, NOW + drv.START_GRACE_S + 1)
    assert late["state"] == "unchecked"
    assert late["detail"].startswith("No live check ran")


def test_the_check_prompt_only_looks():
    text = drv.check_notes({"where": "https://acme.test"})
    assert text.startswith("It runs at: https://acme.test.")
    for word in ("sign-ups", "purchases", "messages", "deploys", "real data"):
        assert word in text
    # It names the section the verify prompt really has (read cold in the
    # live round: "the project's own notes above" named nothing there), and
    # it overrides the person-step rules' "do any setup their step needs".
    assert "the repository's standing instructions above" in text
    assert "no setting things up for a person's step" in text
    assert "Never ask for, use or write down a sign-in" in text
    assert len(text) <= 2000


def test_start_check_that_really_cannot_never_claims_a_check(monkeypatch):
    monkeypatch.setattr(
        drv,
        "_plan_for",
        lambda item: ("", "its repository is not on this computer", False),
    )
    got = asyncio.run(drv.start_check(_item(merged_at=NOW), RUNS))
    assert got["state"] == "unchecked"
    assert got["detail"] == "No live check ran: its repository is not on this computer."


def test_a_pass_starts_the_check_once_the_deploy_is_seen(monkeypatch):
    _runs(minutes=0)
    _put(_item("A", merged_at=time.time() - 5, merge_sha="abc1234"))
    started = []

    async def fake_start(item, prod):
        started.append(item["id"])
        return {"plan": "P", "state": "running", "started_at": NOW}

    async def no_pr(url, now=None):
        return -1, {}

    monkeypatch.setattr(drv, "start_check", fake_start)
    monkeypatch.setattr(drv, "pr_by_url", no_pr)
    monkeypatch.setattr(drv, "_snapshot", lambda: [])
    running = asyncio.run(drv._run_pass(False))
    assert started == ["A"] and running
    item = wo.read()["items"]["A"]
    assert item["deploy"]["seen_at"] and item["check"]["state"] == "running"
    # Not started twice.
    monkeypatch.setattr(drv, "read_check", lambda check, now: check)
    asyncio.run(drv._run_pass(False))
    assert started == ["A"]


def test_a_pass_leaves_projects_with_nowhere_set_up_alone(monkeypatch):
    _put(_item("A", merged_at=NOW - 5))

    async def boom(item, prod):
        raise AssertionError("no check where nothing is set up")

    monkeypatch.setattr(drv, "start_check", boom)
    monkeypatch.setattr(drv, "_snapshot", lambda: [])
    assert asyncio.run(drv._run_pass(False)) is False


def test_wrong_is_handed_to_the_session(monkeypatch):
    _put(_item("A", merged_at=NOW))
    wo.act("A", "wrong", "the totals are off by one")
    told = []

    async def fake(item):
        told.append(item["answer"]["note"])
        return {"told": "queued", "reopened": True, "title": "t-A"}

    monkeypatch.setattr(drv, "deliver_wrong", fake)
    got = asyncio.run(drv.after_action("A", "wrong"))
    assert told == ["the totals are off by one"] and got["reopened"]
    assert wo.read()["items"]["A"]["answer"]["sent"] is True
    # Delivered once: the pass does not send it again.
    monkeypatch.setattr(drv, "_snapshot", lambda: [])
    asyncio.run(drv._run_pass(False))
    assert len(told) == 1
    assert "the totals are off by one" in drv.wrong_prompt(
        {"branch": "b"}, "the totals are off by one"
    )


# --------------------------------------------------------------------------- #
# The two cards
# --------------------------------------------------------------------------- #
def test_live_check_card_shows_what_the_agent_saw():
    _runs()
    _put(
        _item(
            "A",
            merged_at=NOW,
            check={
                "state": "needs_you",
                "detail": "One step needs you.",
                "evidence": "Passed: health. 200",
                "at": NOW,
            },
        ),
        _item("B", merged_at=NOW, check={"state": "running"}),
    )
    got = [c for c in cards_mod.cards(NOW) if c["kind"] == "live_check"]
    assert len(got) == 1
    card = got[0]
    assert card["band"] == "to_check" and card["headline"] == "Does t-A work live?"
    assert card["yes"]["label"] == "It works"
    assert card["no"]["label"] == "Something's wrong..." and card["no"]["note_required"]
    assert card["folds"][0]["body"] == "Passed: health. 200"
    assert card["_acts"]["yes"][0]["path"] == "/api/work-open/A/works"
    assert card["_acts"]["no"][0]["path"] == "/api/work-open/A/wrong"
    assert card["_acts"]["no"][0]["json"] == {"note": "{note}"}


def test_project_production_card_is_asked_once():
    _put(_item("A", slug="web", project="web", merged_at=NOW))
    got = [c for c in cards_mod.cards(NOW) if c["kind"] == "project_production"]
    assert len(got) == 1
    card = got[0]
    assert card["headline"] == "Where does web run once it's merged?"
    assert card["session"] is None and card["band"] == "yours"
    assert card["yes"]["label"] == "It runs here..."
    assert card["no"]["label"] == "Nothing to deploy"
    assert card["extras"] == [{"label": "Not now", "op": "later"}]
    assert card["_acts"]["no"][0]["json"] == {"slug": "web", "kind": "nothing"}
    assert card["_acts"]["later"][0]["method"] == "PUT"
    wo.note_asked("web", "nothing")
    assert not [c for c in cards_mod.cards(NOW) if c["kind"] == "project_production"]


def test_the_cards_reach_the_needs_you_list(monkeypatch):
    from backend.web.core import decisions

    _put(_item("A", slug="web", project="web", merged_at=NOW))
    kinds = {c["kind"] for c in decisions.decisions()}
    assert "project_production" in kinds


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    from backend.web.core import auth, guests
    from backend.web.routes import work_open as routes

    async def yes(scope):
        return True

    monkeypatch.setattr(guests, "scope_guest", lambda req: None)
    monkeypatch.setattr(auth, "may_configure", yes)

    async def after(item_id, action):
        return {"told": "sent"} if action == "wrong" else {}

    monkeypatch.setattr(drv, "after_action", after)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def test_routes(client):
    _runs()
    _put(_item("A", merged_at=NOW))
    got = client.get("/api/work-open").json()
    assert got["items"][0]["stage"] == "deploy"
    assert client.post("/api/work-open/A/wrong", json={}).status_code == 400
    r = client.post("/api/work-open/A/wrong", json={"note": "off by one"})
    assert r.status_code == 200 and r.json()["delivered"] == {"told": "sent"}
    assert r.json()["item"]["stage"] == "building"
    assert r.json()["item"]["line"] == "Sent back: off by one"
    assert client.post("/api/work-open/nope/works").status_code == 404
    r = client.post("/api/work-open/A/open")
    assert r.json() == {"ok": True, "title": "t-A", "device": "", "session_open": True}
    r = client.post("/api/work-open/A/set_aside")
    assert r.json()["item"]["stage"] == "done"
    assert client.get("/api/work-open").json()["items"] == []
    assert len(client.get("/api/work-open?done=1").json()["items"]) == 1
    r = client.put(
        "/api/projects/production",
        json={"slug": "web", "kind": "runs", "where": "https://w.test"},
    )
    assert r.status_code == 200 and r.json()["production"]["kind"] == "runs"
    r = client.put("/api/projects/production", json={"slug": "web", "kind": "x"})
    assert r.status_code == 400 and "kind" in r.json()["error"]


def test_production_is_the_owners_and_guests_see_nothing(client, monkeypatch):
    from backend.web.core import auth, guests

    async def no(scope):
        return False

    monkeypatch.setattr(auth, "may_configure", no)
    r = client.put("/api/projects/production", json={"slug": "a", "kind": "nothing"})
    assert r.status_code == 403
    # "Not now" writes no setting: any card answer may say it.
    r = client.put("/api/projects/production", json={"slug": "a", "kind": "later"})
    assert r.status_code == 200 and wo.read()["asked"]["a"]["answer"] == "later"
    monkeypatch.setattr(guests, "scope_guest", lambda req: {"id": "g"})
    assert client.get("/api/work-open").status_code == 403


# --------------------------------------------------------------------------- #
# The live stop on routes that merge
# --------------------------------------------------------------------------- #
def test_live_stop():
    from backend.web.core.flight_kinds import live

    judge = live.judge
    assert (
        judge({}, {}, {}, {"live": {"stage": "", "kind": ""}}, NOW)["action"] == "wait"
    )
    skip = judge({}, {}, {}, {"live": {"stage": "done", "kind": "nothing"}}, NOW)
    assert skip == {"action": "advance", "note": live.NOWHERE_NOTE}
    done = judge(
        {},
        {},
        {},
        {"live": {"stage": "done", "kind": "runs", "line": wo.LINE_WORKS}},
        NOW,
    )
    assert done["action"] == "done" and done["detail"]["receipt"] == wo.LINE_WORKS
    fail = judge(
        {},
        {},
        {},
        {"live": {"stage": "failed", "kind": "runs", "line": "Live check failed: x"}},
        NOW,
    )
    assert fail == {"action": "fail", "reason": "Live check failed: x"}
    wait = judge(
        {},
        {},
        {},
        {"live": {"stage": "deploy", "kind": "runs", "line": wo.LINE_DEPLOY}},
        NOW,
    )
    assert wait["action"] == "wait" and wait["note"] == wo.LINE_DEPLOY


def test_merging_builtins_end_with_the_live_stop_and_saved_routes_are_untouched():
    from backend.web.core import flights as F

    for pid in ("builtin:ticket", "builtin:botpr"):
        assert F._builtin_defaults()[pid]["steps"][-1]["kind"] == "live"
    for pid in ("builtin:pr", "builtin:schedule"):
        assert all(s["kind"] != "live" for s in F._builtin_defaults()[pid]["steps"])


# --------------------------------------------------------------------------- #
# The away strip, the quiet checker, MCP
# --------------------------------------------------------------------------- #
def test_away_merge_waiting_for_its_check_has_not_finished_anything():
    from backend.web.core import away

    a = {"start": NOW - 100, "end": NOW + 100, "back": True}
    rows = [
        {"title": "w", "work": {"stage": "deploy"}},
        {"title": "d", "work": {"stage": "done"}},
        {"title": "n", "work": None},
    ]
    landed = [
        {"session": "w", "at": NOW},
        {"session": "d", "at": NOW},
        {"session": "n", "at": NOW},
        {"session": "gone", "at": NOW, "short": wo.LINE_WORKS},
    ]
    got = away.summary([], rows, now=NOW, landed=landed, away=a)
    shown = {r["session"]: r["short"] for r in got["finished"]["rows"]}
    assert "w" not in shown and "d" in shown and "n" in shown
    assert shown["gone"] == wo.LINE_WORKS


def test_the_quiet_live_checker_closes_once_its_check_is_over(monkeypatch):
    from backend.web.core import quiet_sessions as q
    from backend.web.core import test_plans as tp

    assert "live_check" in q.KINDS
    monkeypatch.setattr(tp, "find_by_run_session", lambda t: "P")
    monkeypatch.setattr(tp, "get", lambda pid: {"state": "running"})
    rec = {"why": "live_check", "since": NOW}
    assert q.job_over("c", rec, NOW) is False
    monkeypatch.setattr(tp, "get", lambda pid: {"state": "done"})
    assert q.job_over("c", rec, NOW) is True


def test_mcp_list_work_open_is_a_read():
    from backend.mcp.work_open import WorkOpenTools

    class Api:
        def __init__(self):
            self.paths = []

        def get(self, path):
            self.paths.append(path)
            return {
                "items": [
                    {"id": "A", "title": "a", "stage": "deploy", "actions": ["works"]},
                    {"id": "B", "title": "b", "stage": "failed", "actions": []},
                ],
                "counts": {"deploy": 1, "failed": 1},
                "ask_project": [],
            }

    box = WorkOpenTools()
    box.api = Api()
    got = box.list_work_open({"stage": "failed"}, None)
    assert [i["id"] for i in got["items"]] == ["B"] and "actions" not in got["items"][0]
    assert box.api.paths == ["/api/work-open?done=0"]
    box.list_work_open({"include_done": True, "title": "a"}, None)
    assert box.api.paths[-1] == "/api/work-open?done=1"


# --------------------------------------------------------------------------- #
# Walk F7: what is there, and the next step — never just "Not merged yet"
# --------------------------------------------------------------------------- #
def test_not_merged_says_what_is_there_and_the_next_step():
    def row(**kw):
        base = {
            "title": "t-A",
            "status": "Running",
            "started": True,
            "activity": "idle",
            "stage": "agent",
            "last_turn": {"at": NOW - 60},
        }
        base.update(kw)
        return base

    dirty = row(
        diff_stat={
            "files": 3,
            "additions": 40,
            "deletions": 2,
            "uncommitted": {"files": 3},
        }
    )
    got = wo.decide(_item(), RUNS, dirty, NOW)
    assert got["line"] == "Finished, 3 files not committed"
    assert got["stage"] == "you"
    assert "commit" in got["why"].lower()
    one = row(diff_stat={"files": 1, "uncommitted": {"files": 1}})
    assert (
        wo.decide(_item(), RUNS, one, NOW)["line"] == "Finished, 1 file not committed"
    )
    committed = row(
        stage="committed", diff_stat={"files": 3, "uncommitted": {"files": 0}}
    )
    assert wo.decide(_item(), RUNS, committed, NOW)["line"] == wo.LINE_COMMITTED
    pushed = row(stage="pushed", diff_stat={"files": 3, "uncommitted": {"files": 0}})
    assert wo.decide(_item(), RUNS, pushed, NOW)["line"] == wo.LINE_PUSHED
    pr = row(stage="pr", pr_url="https://github.com/acme/web/pull/7")
    assert wo.decide(_item(), RUNS, pr, NOW)["line"] == wo.LINE_PR_OPEN
    for r in (committed, pushed, pr):
        assert wo.decide(_item(), RUNS, r, NOW)["why"]
    # Still working through its turn: what is there, not yet "Finished".
    busy = dict(dirty, last_turn=None)
    assert wo.decide(_item(), RUNS, busy, NOW)["line"] == "3 files not committed"
    # Nothing known about the row: as before.
    assert (
        wo.decide(_item(), RUNS, {"title": "x", "status": "Running"}, NOW)["line"]
        == wo.LINE_NOT_MERGED
    )


def test_merged_where_nobody_said_where_it_runs_is_not_done_until_answered():
    """Day-two audit: merged work in a project never set up read done. It
    reads "Merged" with the one thing left, and no card of its own (the
    project's question is the card); "Not now" makes it finished, worded as
    never checked live."""
    _put(_item("A", merged_at=NOW))
    got = wo.listing(rows=[], now=NOW + 60)["items"]
    assert [(i["id"], i["stage"], i["line"]) for i in got] == [
        ("A", "you", wo.LINE_MERGED)
    ]
    assert got[0]["why"] == wo.WHY_NO_PLACE == "Not checked live: say where it runs"
    assert wo.listing(rows=[], now=NOW + 60)["counts"]["you"] == 1
    d = wo.decide(wo.read()["items"]["A"], {"kind": ""}, None, NOW + 60)
    assert d["code"] == "no_place" and d["code"] not in cards_mod.CARD_CODES
    wo.note_asked(wo.read()["items"]["A"]["slug"], "later")
    assert not wo.listing(rows=[], now=NOW + 120)["items"]
    done = wo.listing(rows=[], now=NOW + 120, with_done=True)["items"]
    assert [(i["stage"], i["line"]) for i in done] == [
        ("done", "Merged · no live check set")
    ]
