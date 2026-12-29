"""Open work against a real git repository (wave 1.28, the lead's review):
the driver finds merges itself (squash, merge commit, fast-forward, a closed
session, a pull request closed without merging) with the REAL merge time; a
session that goes on after its work was done starts a new round only on new
commits; a closed session with no checklist gets one written from the merged
change; a later deployed commit that has ours counts; a late deploy or check
is a card; one card per work; a project with no GitHub remote is keyed by its
path, for Verify too; "Not now" and the phone rules.

GitHub and the agent are stand-ins (``drv._github``, ``test_plans
._generate_steps``, the server's ``run_test_plan``); git is real.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.responses import JSONResponse

from backend.config import settings as settings_mod
from backend.web.core import phone_gate
from backend.web.core import test_plans as tp
from backend.web.core import work_open as wo
from backend.web.core import work_open_cards as cards_mod
from backend.web.core import work_open_driver as drv

#: Fixed commit times, so "the real merge time" is checkable.
T_BASE = 1_790_000_000
T_MERGE = 1_790_050_000


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    settings_mod.invalidate()
    for memo in (drv._MERGE_NEXT, drv._PR_CACHE, drv._CONTAINS, drv._NEW_WORK):
        memo.clear()
    drv._OFFLINE.update(until=0.0, wait=0.0)
    tp._SLUG_MEMO.clear()
    tp._HEADS_FETCHED.clear()

    async def no_github(path):
        return -1, "no GitHub token is set up"

    monkeypatch.setattr(drv, "_github", no_github)
    monkeypatch.setattr(drv, "_gh_view", lambda url: (-1, {}))
    yield
    settings_mod.invalidate()


def _git(cwd, *args, at=None) -> str:
    env = dict(os.environ)
    env.update(
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
    )
    if at is not None:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "@%d +0000" % at
    out = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return out.stdout.decode().strip()


def _commit(cwd, name, text, at, msg=None) -> str:
    Path(cwd, name).write_text(text)
    _git(cwd, "add", name)
    _git(cwd, "commit", "-q", "-m", msg or ("add " + name), at=at)
    return _git(cwd, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path):
    """``origin`` (bare), ``work`` (the session's clone, on ``feat``) and
    ``hub`` (where "GitHub" merges and pushes main)."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    _git(work, "checkout", "-q", "-b", "main")
    _commit(work, "README", "base\n", T_BASE)
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-q", "-b", "feat")
    _commit(work, "feature.txt", "one\n", T_BASE + 100)
    head = _commit(work, "feature.txt", "one\ntwo\n", T_BASE + 200, "more")
    _git(work, "push", "-q", "origin", "feat")
    hub = tmp_path / "hub"
    _git(tmp_path, "clone", "-q", str(origin), str(hub))
    _git(hub, "checkout", "-q", "main")
    return {"origin": origin, "work": work, "hub": hub, "head": head}


def _merge(hub, how, at=T_MERGE) -> str:
    _git(hub, "fetch", "-q", "origin")
    if how == "squash":
        _git(hub, "merge", "-q", "--squash", "origin/feat")
        _git(hub, "commit", "-q", "-m", "feat (#1)", at=at)
    elif how == "merge":
        _git(hub, "merge", "-q", "--no-ff", "-m", "Merge feat", "origin/feat", at=at)
    else:
        _git(hub, "merge", "-q", "--ff-only", "origin/feat")
    _git(hub, "push", "-q", "origin", "main")
    return _git(hub, "rev-parse", "HEAD")


def _item(repos, **more) -> dict:
    out = {
        "id": "L1",
        "title": "feat-work",
        "task": "add the feature",
        "repo": "acme",
        "project": "acme",
        "slug": wo.project_key(str(repos["work"])),
        "repo_root": str(repos["work"]),
        "worktree": str(repos["work"]),
        "branch": "feat",
        "head_sha": repos["head"],
        "merged_at": 0.0,
        "session_open": False,
        "created_at": time.time() - 3600,
        "deploy": {},
        "check": {},
        "answer": {},
    }
    out.update(more)
    return out


def _put(*items, baseline=None):
    def apply(data):
        data["baseline_at"] = baseline if baseline is not None else T_BASE - 10
        for it in items:
            data["items"][it["id"]] = dict(it)

    wo.mutate(apply)


def _resolve_all():
    return asyncio.run(drv._resolve_merges(wo.all_items(), time.time(), 10))


def _forget_rate():
    """As if the next look were minutes later (the driver's and the fetch's
    own rates)."""
    drv._MERGE_NEXT.clear()
    tp._HEADS_FETCHED.clear()


# --------------------------------------------------------------------------- #
# 1. Merges are found from the item, with the real merge time
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("how", ["squash", "merge", "ff"])
def test_a_closed_sessions_merge_is_found_with_its_real_time(repos, how):
    _put(_item(repos))
    _resolve_all()  # before the merge: its work is off the live branch
    item = wo.read()["items"]["L1"]
    assert item["merged_at"] == 0.0 and item.get("off_live") is True
    landed = _merge(repos["hub"], how)
    _forget_rate()
    _resolve_all()
    item = wo.read()["items"]["L1"]
    assert item["pr_state"] == "merged"
    if how == "ff":
        # A fast-forward has no merge record: the commit's own time.
        assert item["merged_at"] == T_BASE + 200 and item["merge_sha"] == repos["head"]
    else:
        assert item["merged_at"] == T_MERGE and item["merge_sha"] == landed
    assert item["merged_head"] == repos["head"]


def test_a_branch_with_no_work_of_its_own_is_not_a_merge(repos):
    # The branch's head is on main from the start (nothing of its own).
    base = _git(repos["work"], "rev-parse", "origin/main")
    _put(_item(repos, head_sha=base))
    _resolve_all()
    item = wo.read()["items"]["L1"]
    assert item["merged_at"] == 0.0 and not item.get("off_live")


def test_a_merge_from_before_the_update_leaves_the_list(repos):
    # A 0.24 home: the work was merged before this build first looked.
    _put(_item(repos, off_live=True), baseline=T_MERGE + 1000)
    _merge(repos["hub"], "merge")
    _resolve_all()
    data = wo.read()
    assert "L1" not in data["items"] and "L1" in data["ignored"]


def test_the_pull_request_by_its_address_gives_the_merge_time(repos, monkeypatch):
    calls = []

    async def github(path):
        calls.append(path)
        if path == "/repos/acme/app/pulls/7":
            return 200, {
                "state": "closed",
                "merged_at": "2026-09-23T12:00:00Z",
                "closed_at": "2026-09-23T12:00:00Z",
                "merge_commit_sha": "c0ffee" + "0" * 34,
                "head": {"sha": repos["head"]},
            }
        return 404, {}

    monkeypatch.setattr(drv, "_github", github)
    _put(_item(repos, pr_url="https://github.com/acme/app/pull/7", merge_hint_at=1.0))
    _resolve_all()
    item = wo.read()["items"]["L1"]
    assert item["merged_at"] == 1_790_164_800.0  # 2026-09-23T12:00:00Z
    assert item["merge_sha"].startswith("c0ffee") and item["pr_state"] == "merged"
    assert calls == ["/repos/acme/app/pulls/7"]


def test_a_pull_request_closed_without_merging_is_said(repos, monkeypatch):
    async def github(path):
        return 200, {
            "state": "closed",
            "merged_at": None,
            "closed_at": "2026-09-21T12:00:00Z",
            "head": {"sha": repos["head"]},
        }

    monkeypatch.setattr(drv, "_github", github)
    _put(_item(repos, pr_url="https://github.com/acme/app/pull/7"))
    _resolve_all()
    item = wo.read()["items"]["L1"]
    assert item["pr_state"] == "closed" and item["merged_at"] == 0.0
    got = wo.decide(item, {"kind": "runs"}, None)
    assert (got["stage"], got["line"]) == ("you", wo.LINE_PR_CLOSED)
    assert "set_aside" in wo.actions_for(item, got["stage"], got["code"])
    card = cards_mod.cards()[0]
    assert card["kind"] == "live_check" and card["yes"]["label"] == "Set it aside"
    assert card["_acts"]["yes"][0]["path"] == "/api/work-open/L1/set_aside"


def test_github_out_of_reach_backs_off(repos, monkeypatch):
    calls = []

    async def github(path):
        calls.append(path)
        return 0, "connection refused"

    monkeypatch.setattr(drv, "_github", github)
    _put(_item(repos, pr_url="https://github.com/acme/app/pull/7"))
    _resolve_all()
    assert len(calls) == 1 and drv._offline(time.time())
    _forget_rate()
    _resolve_all()  # offline: GitHub is not asked again yet
    assert len(calls) == 1


def test_items_are_asked_a_few_a_pass_and_not_every_pass(repos, monkeypatch):
    asked = []

    async def fake(item, now=None):
        asked.append(item["id"])
        return {}

    monkeypatch.setattr(drv, "resolve_merge", fake)
    _put(*[_item(repos, id="L%d" % i) for i in range(12)])
    now = time.time()
    asyncio.run(drv._resolve_merges(wo.all_items(), now, drv.MERGE_BATCH))
    assert len(asked) == drv.MERGE_BATCH
    asyncio.run(drv._resolve_merges(wo.all_items(), now + 1, drv.MERGE_BATCH))
    assert len(asked) == 12  # the rest, not the first eight again


# --------------------------------------------------------------------------- #
# 3. A session that goes on: a new round only on new commits
# --------------------------------------------------------------------------- #
def _merged_item(repos, **more):
    return _item(
        repos,
        merged_at=float(T_MERGE),
        merged_head=repos["head"],
        merge_sha=repos["head"],
        pr_state="merged",
        session_open=True,
        pr_url="https://github.com/acme/app/pull/7",
        stage="done",
        done_at=time.time(),
        **more,
    )


def test_new_commits_after_done_start_a_new_round_and_keep_the_old(repos):
    _merge(repos["hub"], "squash")
    _git(repos["work"], "fetch", "-q", "origin")
    _put(_merged_item(repos, answer={"op": "works", "at": 1.0}))
    # A passing glitch: the same commits, nothing new.
    assert drv._new_rounds(wo.all_items(), time.time()) == 0
    new = _commit(repos["work"], "more.txt", "x\n", T_MERGE + 100)
    drv.sync(
        [
            {
                "title": "feat-work",
                "lineage_id": "L1",
                "branch": "feat",
                "repo": "acme",
                "git_repo": True,
                "pr_url": "https://github.com/acme/app/pull/7",
            }
        ],
        time.time(),
        roots={},
        heads={"feat-work": (str(repos["work"]), new)},
    )
    assert drv._new_rounds(wo.all_items(), time.time()) == 1
    data = wo.read()["items"]
    item, kept = data["L1"], data["L1~1"]
    assert item["merged_at"] == 0.0 and item["answer"] == {} and item["round"] == 1
    # The old pull request is not taken for the new round's.
    assert item["pr_url"] == "" and "pull/7" in item["old_prs"][0]
    assert kept["frozen"]["stage"] == "done" and kept["frozen"]["line"] == wo.LINE_WORKS
    listed = {i["id"]: i for i in wo.listing(rows=[], with_done=True)["items"]}
    assert listed["L1~1"]["stage"] == "done" and listed["L1"]["stage"] == "building"
    # The old PR seen again on the row does not come back.
    drv.sync(
        [
            {
                "title": "feat-work",
                "lineage_id": "L1",
                "branch": "feat",
                "repo": "acme",
                "git_repo": True,
                "pr_url": "https://github.com/acme/app/pull/7",
                "pr_merged": True,
            }
        ],
        time.time(),
        roots={},
        heads={"feat-work": (str(repos["work"]), new)},
    )
    assert wo.read()["items"]["L1"]["pr_url"] == ""


def test_a_rebase_onto_the_merge_with_nothing_new_is_not_a_round(repos):
    _merge(repos["hub"], "squash")
    _git(repos["work"], "fetch", "-q", "origin")
    _git(repos["work"], "reset", "-q", "--hard", "origin/main")
    head = _git(repos["work"], "rev-parse", "HEAD")
    _put(_merged_item(repos, head_sha=head))
    assert drv._new_rounds(wo.all_items(), time.time()) == 0


# --------------------------------------------------------------------------- #
# 4. No checklist: one is written from the merged change, then run
# --------------------------------------------------------------------------- #
def test_a_closed_session_with_no_checklist_gets_one_written_then_run(
    repos, monkeypatch
):
    landed = _merge(repos["hub"], "squash")
    _git(repos["work"], "fetch", "-q", "origin")
    seen_diff = {}

    def writer(plan, program, worktree, target=None, focus=""):
        # The stand-in agent: it reads what the real generator reads.
        seen_diff["stat"], seen_diff["patch"] = tp._range_diff(plan["repo_root"], plan)
        steps = [
            {
                "id": "s1",
                "text": "Open the feature page",
                "expect": "two lines",
                "actor": "agent",
            }
        ]
        return "S", tp._normalize_steps(steps), ""

    monkeypatch.setattr(tp, "_generate_steps", writer)
    ran = []

    class Srv:
        ENGINE = type("E", (), {"instances": {}})()

        @staticmethod
        async def run_test_plan(pid, _req, body):
            ran.append((pid, body["environment"]))
            return JSONResponse({"session": "checker-1"}, status_code=200)

    monkeypatch.setattr(drv, "_server", lambda: Srv)
    monkeypatch.setattr(drv, "_mark_quiet", lambda title: None)
    item = _item(repos, merged_at=float(T_MERGE), merge_sha=landed)
    prod = {"kind": "runs", "where": "https://acme.test"}
    first = asyncio.run(drv.start_check(item, prod))
    pid = drv.live_plan_id(item)
    assert first == dict(first, plan=pid, state="writing") and not ran
    drv._WRITING[pid].join(10)
    assert "feature.txt" in seen_diff["stat"] and "+two" in seen_diff["patch"]
    plan = tp.get(pid)
    assert plan["steps"] and plan["notified_at"]
    # The next pass: written, so it runs (in a checker, looking only).
    back = drv.read_writing(first)
    assert back["state"] == "" and back["plan"] == pid
    item["check"] = back
    second = asyncio.run(drv.start_check(item, prod))
    assert second["state"] == "running" and ran == [(pid, "live")]


def test_no_live_check_ran_only_when_writing_really_failed(repos, monkeypatch):
    landed = _merge(repos["hub"], "squash")

    def writer(*a, **k):
        raise tp.TestPlanError("no CLI can answer headlessly")

    monkeypatch.setattr(tp, "_generate_steps", writer)
    item = _item(repos, merged_at=float(T_MERGE), merge_sha=landed)
    first = asyncio.run(drv.start_check(item, {"kind": "runs"}))
    drv._WRITING[first["plan"]].join(10)
    back = drv.read_writing(first)
    assert back["state"] == "unchecked"
    assert back["detail"].startswith("No live check ran: its checklist could not")
    item["check"] = back
    got = wo.decide(item, {"kind": "runs"}, None)
    assert got["stage"] == "you" and got["code"] == "no_check"
    assert wo.actions_for(item, "you", "no_check")[0] == "check_now"
    card = cards_mod.live_card(item, time.time(), got)
    assert card["yes"]["label"] == "Try again"
    assert card["_acts"]["yes"][0]["path"].endswith("/check_now")


# --------------------------------------------------------------------------- #
# 5. A newer deploy counts
# --------------------------------------------------------------------------- #
def test_a_later_commit_on_the_version_address_has_ours(repos, monkeypatch):
    landed = _merge(repos["hub"], "merge")
    later = _commit(repos["hub"], "other.txt", "x\n", T_MERGE + 500)
    _git(repos["hub"], "push", "-q", "origin", "main")
    older = _git(repos["hub"], "rev-parse", "HEAD~2")
    shown = {"text": ""}
    monkeypatch.setattr(drv, "fetch_version", lambda url: (200, shown["text"]))
    item = _item(repos, merged_at=float(T_MERGE), merge_sha=landed)
    prod = {"ready": "url", "version_url": "https://acme.test/version"}
    shown["text"] = json.dumps({"commit": later})
    seen, why = asyncio.run(drv.deploy_signal(item, prod, time.time()))
    assert seen == "seen" and "which has %s" % landed[:7] in why
    drv._CONTAINS.clear()
    shown["text"] = json.dumps({"commit": older})
    assert asyncio.run(drv.deploy_signal(item, prod, time.time()))[0] == "waiting"


def test_without_the_commit_here_githubs_compare_says(monkeypatch):
    async def github(path):
        if "/compare/" in path:
            return 200, {"status": "ahead"}
        return 404, {}

    monkeypatch.setattr(drv, "_github", github)
    assert asyncio.run(drv.contains("", "acme/app", "a" * 40, "b" * 40))


def test_a_run_cancelled_for_a_newer_one_is_not_a_failed_deploy(repos, monkeypatch):
    landed = _merge(repos["hub"], "merge")
    later = _commit(repos["hub"], "other.txt", "x\n", T_MERGE + 500)
    _git(repos["hub"], "push", "-q", "origin", "main")
    runs = [
        {
            "name": "Deploy to production",
            "head_sha": later,
            "created_at": "2026-09-21T12:10:00Z",
            "status": "completed",
            "conclusion": "success",
        },
        {
            "name": "Deploy to production",
            "head_sha": landed,
            "created_at": "2026-09-21T12:00:00Z",
            "status": "completed",
            "conclusion": "cancelled",
        },
        {
            "name": "CI",
            "head_sha": landed,
            "created_at": "2026-09-21T12:00:00Z",
            "status": "completed",
            "conclusion": "success",
        },
    ]

    async def github(path):
        if "/deployments" in path:
            return 200, []
        if "/actions/runs" in path:
            return 200, {"workflow_runs": runs}
        return 404, {}

    monkeypatch.setattr(drv, "_github", github)
    seen, why = asyncio.run(
        drv.github_deploy("acme/app", landed, str(repos["work"]), "", "main")
    )
    assert seen == "seen" and "believed: Deploy to production" in why
    # Ours cancelled with nothing newer finished: still waiting, not failed.
    runs[0]["status"] = "in_progress"
    assert (
        asyncio.run(
            drv.github_deploy("acme/app", landed, str(repos["work"]), "", "main")
        )[0]
        == "waiting"
    )


# --------------------------------------------------------------------------- #
# 6. Waiting forever is a card
# --------------------------------------------------------------------------- #
def test_a_deploy_not_seen_for_hours_is_a_card_and_keep_waiting_waits(monkeypatch):
    now = time.time()
    item = {
        "id": "L1",
        "title": "w",
        "slug": "acme",
        "merged_at": now - 3 * 3600,
        "merge_sha": "a" * 40,
        "deploy": {"why": "the version address does not show aaaaaaa yet"},
        "check": {},
        "answer": {},
        "session_open": False,
    }
    prod = {"kind": "runs", "ready": "url"}
    got = wo.decide(item, prod, None, now)
    assert (got["stage"], got["line"], got["code"]) == (
        "you",
        wo.LINE_DEPLOY_LATE,
        "late_deploy",
    )
    assert "does not show" in got["why"]
    assert wo.actions_for(item, "you", "late_deploy")[:3] == [
        "check_now",
        "wrong",
        "keep_waiting",
    ]
    # Four times what is usual there, when that is longer.
    assert wo.decide(item, dict(prod, usual_s=3600), None, now)["stage"] == "deploy"
    card = cards_mod.live_card(item, now, got)
    assert card["headline"] == "The deploy of w hasn't shown up"
    assert card["yes"]["label"] == "Check now"
    assert {"label": "Keep waiting", "op": "keep_waiting"} in card["extras"]
    wo.mutate(lambda d: d["items"].__setitem__("L1", dict(item)))
    wo.act("L1", "keep_waiting", now=now)
    after = wo.read()["items"]["L1"]
    assert wo.decide(after, prod, None, now)["stage"] == "deploy"
    assert wo.decide(after, prod, None, now + 3 * 3600)["stage"] == "you"


def test_a_check_that_never_answers_is_a_card():
    now = time.time()
    item = {
        "id": "L1",
        "title": "w",
        "merged_at": now - 9000,
        "deploy": {"seen_at": now - 8000},
        "check": {"state": "running", "started_at": now - 2 * 3600},
        "answer": {},
    }
    got = wo.decide(item, {"kind": "runs"}, None, now)
    assert (got["line"], got["code"]) == (wo.LINE_CHECK_LATE, "late_check")


# --------------------------------------------------------------------------- #
# 7. One card per work
# --------------------------------------------------------------------------- #
def test_the_checklists_own_verify_card_does_not_show_beside_live_check():
    wo.mutate(
        lambda d: d["items"].__setitem__(
            "L1", {"id": "L1", "check": {"plan": "feat-work", "state": "needs_you"}}
        )
    )
    built = [
        {"kind": "verify", "_key": "verify:feat-work@123:needs_you"},
        {"kind": "verify", "_key": "verify:other@1:failed"},
        {"kind": "live_check", "_key": "x"},
    ]
    kept = cards_mod.without_held_verify(built)
    assert [c["_key"] for c in kept] == ["verify:other@1:failed", "x"]


def test_a_failed_live_check_sent_back_is_not_the_fix_rounds_verify():
    """Seen walking the live round (tests/e2e/liveround): the agent's fix
    commit started a new round, which forgot the checklist of the live
    check it had failed; the row read "Verify failed" (needs you) and a
    Verify card asked again about a failure already sent back."""
    now = time.time()
    data = {
        "items": {
            "L1": {
                "id": "L1",
                "title": "w",
                "slug": "acme",
                "merged_at": now - 300,
                "check": {"plan": "w", "state": "failed", "at": now - 200},
                "answer": {"how": "send_back", "sent": True, "sent_at": now - 100},
            }
        }
    }
    wo.close_round(data, data["items"]["L1"], now)
    item = data["items"]["L1"]
    assert item["check"] == {} and item["answer"] == {}
    old = {"plan": "w", "state": "failed", "at": now - 200}
    row = {"title": "w", "verify": dict(old)}
    assert "verify" not in wo.row_for(item, row)
    # A Verify the person runs on the fix itself is the fix's own again.
    fresh = {"plan": "w", "state": "failed", "at": now + 60}
    assert wo.row_for(item, {"title": "w", "verify": fresh})["verify"] == fresh
    wo.mutate(lambda d: d["items"].__setitem__("L1", item))
    built = [
        {"kind": "verify", "_key": "verify:w@%s:failed" % (now - 200)},
        {"kind": "verify", "_key": "verify:w@%s:failed" % (now + 60)},
    ]
    kept = cards_mod.without_held_verify(built)
    assert [c["_key"] for c in kept] == ["verify:w@%s:failed" % (now + 60)]


# --------------------------------------------------------------------------- #
# 8. A project with no GitHub remote: its path, for both
# --------------------------------------------------------------------------- #
def test_a_repo_without_github_is_keyed_by_its_path_and_verify_reads_it(tmp_path):
    a = tmp_path / "one" / "app"
    b = tmp_path / "two" / "app"
    for d in (a, b):
        d.mkdir(parents=True)
        _git(d, "init", "-q", "-b", "main")
    ka, kb = wo.project_key(str(a)), wo.project_key(str(b))
    assert ka == tp.settings_key(str(a)) == os.path.realpath(str(a))
    assert ka != kb  # same folder name, two answers
    wo.set_production(
        wo.check_production(
            {"slug": ka, "kind": "runs", "where": "https://one.test", "minutes": 5}
        )
    )
    assert wo.production(ka)["kind"] == "runs" and wo.production(kb)["kind"] == ""
    live = tp.environment(str(a), "live")
    assert live["reach"] == "https://one.test" and live["deploy_minutes"] == 5
    assert tp.environment(str(b), "live")["reach"] == ""


# --------------------------------------------------------------------------- #
# 10. On a phone that may only answer
# --------------------------------------------------------------------------- #
def test_an_answer_only_phone_answers_work_and_starts_nothing_directly():
    ok = phone_gate.answer_only_allowed
    for action in ("works", "set_aside", "reopen", "keep_waiting", "open"):
        assert ok("http", "POST", "/api/work-open/L1/%s" % action), action
    for action in ("wrong", "check_now", "send_back"):
        assert not ok("http", "POST", "/api/work-open/L1/%s" % action), action
    assert ok("http", "GET", "/api/work-open")
    # Through the card, as its neighbours: a Verify card's ops are all open.
    for op in ("yes", "no", "works", "set_aside", "keep_waiting", "check_now"):
        assert phone_gate.answer_only_card_op("live_check", op)
    assert phone_gate.answer_only_card_op("project_production", "later")
    for op in ("yes", "no"):
        assert not phone_gate.answer_only_card_op("project_production", op)


# --------------------------------------------------------------------------- #
# 11. A failed live check or deploy is a Needs you card: Send it back
# --------------------------------------------------------------------------- #
def _failed_item(**more):
    now = time.time()
    out = {
        "id": "L1",
        "title": "hooks",
        "slug": "acme",
        "branch": "feat",
        "merged_at": now - 9000,
        "merge_sha": "a" * 40,
        "session_open": False,
        "deploy": {"seen_at": now - 8000},
        "check": {
            "state": "failed",
            "at": now - 60,
            "detail": "Retries never start.",
            "evidence": "POST /hooks/retry: 202, but the queue stays empty.",
        },
        "answer": {},
    }
    out.update(more)
    return out


def test_a_failed_live_check_is_a_card_that_sends_the_evidence_back(monkeypatch):
    item = _failed_item()
    _put(item)
    settings_mod.invalidate()
    monkeypatch.setattr(wo, "production", lambda slug, s=None: {"kind": "runs"})
    card = next(c for c in cards_mod.cards() if c["kind"] == "live_check")
    assert card["headline"] == "hooks doesn't work live"
    assert card["band"] == "trouble"
    assert card["yes"]["label"] == "Send it back"
    assert card["yes"]["effect"] == "Gives hooks what the check saw, to fix it"
    assert not card["yes"].get("note_required")
    # It works overrides the check: a quiet answer, never the No (a cross).
    assert card["no"] is None
    assert card["extras"][0] == {"label": "It works", "op": "works"}
    assert card["_acts"]["yes"][0]["path"] == "/api/work-open/L1/send_back"
    assert card["_acts"]["works"][0]["path"] == "/api/work-open/L1/works"
    assert "queue stays empty" in card["folds"][0]["body"]
    got = wo.decide(item, {"kind": "runs"}, None)
    assert wo.actions_for(item, got["stage"], got["code"])[0] == "send_back"
    # Sent back with no note: what the check saw goes to the session.
    stored = wo.act("L1", "send_back")
    assert stored["answer"]["op"] == "wrong" and "queue stays empty" in (
        stored["answer"]["saw"]
    )
    prompt = drv.wrong_prompt(stored, "")
    assert "does not work live" in prompt and "queue stays empty" in prompt
    # Read cold, the note says where to commit, how it gets out and what not
    # to touch (the live round, tests/e2e/liveround).
    assert "Commit the fix on %s" % stored["branch"] in prompt
    assert "if you cannot open one, say so" in prompt
    assert "Do not deploy the fix yourself" in prompt
    fresh = drv.wrong_prompt(stored, "", new_session=True)
    assert "this new session, on the live branch, carries it on" in fresh
    assert "Commit the fix on this session's branch" in fresh
    # Answered: the card goes.
    assert not [c for c in cards_mod.cards() if c["kind"] == "live_check"]


def test_the_note_says_what_the_work_was_for_and_where_it_runs(monkeypatch):
    monkeypatch.setattr(
        wo, "production", lambda slug, settings=None: {"where": "https://shop.example"}
    )
    item = {
        "branch": "b",
        "task": "Make the banner say hi",
        "slug": "acme",
        "answer": {"how": "send_back", "saw": "Failed: the banner says bye"},
    }
    p = drv.wrong_prompt(item, "")
    assert "It was for: Make the banner say hi" in p
    assert "It runs at: https://shop.example" in p
    assert "Failed: the banner says bye" in p


def test_a_failed_deploy_is_a_card_too(monkeypatch):
    item = _failed_item(check={}, deploy={"failed": "the Deploy workflow failed"})
    _put(item)
    monkeypatch.setattr(wo, "production", lambda slug, s=None: {"kind": "runs"})
    card = next(c for c in cards_mod.cards() if c["kind"] == "live_check")
    assert card["headline"] == "hooks's deploy failed"
    assert "Deploy workflow failed" in card["folds"][0]["body"]


def test_send_back_before_the_merge_is_refused():
    _put(_failed_item(merged_at=0.0))
    with pytest.raises(wo.ActionError) as err:
        wo.act("L1", "send_back")
    assert err.value.status == 409


# --------------------------------------------------------------------------- #
# 12. Merged work has no review card and no "Ready to review" row
# --------------------------------------------------------------------------- #
def test_merged_work_is_never_ready_to_review():
    from backend import words

    _put(_failed_item(title="search-index", check={}, deploy={}))
    built = [
        {"kind": "review", "session": {"title": "search-index", "lineage_id": "L1"}},
        {"kind": "ready_for_pr", "session": {"title": "other", "lineage_id": "L9"}},
        {"kind": "review", "session": {"title": "search-index", "device": "mini"}},
    ]
    kept = cards_mod.one_card_per_work(built)
    assert [c["session"]["title"] for c in kept] == ["other", "search-index"]
    row = {"title": "search-index", "lineage_id": "L1", "status": "ready"}
    with_work = wo.overlay([dict(row)])[0]
    assert with_work["work"]["merged"] is True
    status = words.row_status(dict(with_work, ready_to_check=True))
    assert status["line"] != "Ready to review" and status["state"] != "review"
    # A new round (new commits): not merged, review comes back.
    wo.mutate(lambda d: d["items"]["L1"].update(merged_at=0.0))
    assert len(cards_mod.one_card_per_work(built)) == 3


# --------------------------------------------------------------------------- #
# 13. One project key, a repository path accepted
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.core import auth, guests
    from backend.web.routes import work_open as routes

    async def yes(scope):
        return True

    monkeypatch.setattr(guests, "scope_guest", lambda req: None)
    monkeypatch.setattr(auth, "may_configure", yes)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def test_a_repository_path_is_made_into_the_one_key(repos, client):
    work = str(repos["work"])
    key = os.path.realpath(work)  # a local origin: no GitHub, the path
    r = client.put(
        "/api/projects/production",
        json={"slug": work, "kind": "runs", "where": "https://a.test"},
    )
    assert r.status_code == 200 and r.json()["slug"] == key
    got = client.get("/api/projects/production", params={"repo": work}).json()
    assert got["key"] == key and got["production"]["kind"] == "runs"
    assert got["project"] == "work"
    _git(repos["work"], "remote", "set-url", "origin", "git@github.com:Acme/App.git")
    tp._SLUG_MEMO.clear()
    assert wo.key_for(work) == "acme/app"
    assert client.get("/api/projects/production").status_code == 400


# --------------------------------------------------------------------------- #
# 14. A suggestion from what GitHub already says
# --------------------------------------------------------------------------- #
def test_the_question_carries_a_suggestion_from_github(monkeypatch):
    calls = []

    async def github(path):
        calls.append(path)
        if path == "/repos/acme/app":
            return 200, {"homepage": ""}
        if path.startswith("/repos/acme/app/deployments?"):
            return 200, [{"id": 5, "statuses_url": "x"}]
        if path.startswith("/repos/acme/app/deployments/5/statuses"):
            return 200, [{"state": "success", "environment_url": "https://app.test"}]
        return 404, {}

    monkeypatch.setattr(drv, "_github", github)
    now = time.time()
    _put(
        {
            "id": "L1",
            "title": "w",
            "slug": "acme/app",
            "project": "acme/app",
            "merged_at": now - 60,
        },
        baseline=now - 3600,
    )
    assert asyncio.run(drv._suggest_pass(now)) == 1
    ask = wo.listing(rows=[])["ask_project"][0]
    assert ask["suggest"] == {
        "where": "https://app.test",
        "from": "its newest successful deployment",
    }
    card = next(c for c in cards_mod.cards() if c["kind"] == "project_production")
    assert card["project"]["suggest"]["where"] == "https://app.test"
    n = len(calls)
    assert asyncio.run(drv._suggest_pass(now + 60)) == 0 and len(calls) == n


def test_the_homepage_comes_first(monkeypatch):
    async def github(path):
        return 200, {"homepage": "https://acme.example"}

    monkeypatch.setattr(drv, "_github", github)
    got = asyncio.run(drv.suggest_where("acme/app"))
    assert got == ("https://acme.example", "the repository's homepage")


def test_a_deploy_row_says_the_minutes_left():
    now = time.time()
    item = {"merged_at": now - 60}
    prod = {"ready": "minutes", "minutes": 5}
    assert wo.wait_text(item, prod, "deploy", now) == "4 more minutes"
    assert wo.wait_text(item, prod, "checking", now) == ""
    assert wo.wait_text(item, {"ready": "github"}, "deploy", now) == ""


# --------------------------------------------------------------------------- #
# A merge made on this computer is seen within seconds (judge 10, daily 4)
# --------------------------------------------------------------------------- #
def test_a_merge_made_here_is_seen_at_once_from_the_refs_without_the_network(
    repos, monkeypatch
):
    """The merge was looked for every five minutes, doubling: "Ready to
    review" stayed five minutes after a merge by hand. The live branch's
    refs on this computer are watched every few seconds instead (one git
    call per repository, no fetch); the network look keeps its own pace."""
    for memo in (drv._REF_TIPS, drv._LIVE_NAME, drv._REF_SEEN):
        memo.clear()
    drv._REF_MOVED.clear()
    _put(_item(repos))
    _resolve_all()  # off the live branch; the next network look is minutes away
    assert wo.read()["items"]["L1"].get("off_live") is True
    assert drv.refs_moved() == {"L1"}  # new to the watch: one local look
    assert drv.refs_moved() == set()  # then only when a tip moves
    assert drv.watch_refs() is False  # nothing moved
    work = repos["work"]
    _git(work, "checkout", "-q", "main")
    _git(work, "merge", "-q", "--no-ff", "-m", "Merge feat", "feat", at=T_MERGE)
    _git(work, "push", "-q", "origin", "main")  # moves origin/main here too
    _git(work, "checkout", "-q", "feat")
    _resolve_all()
    assert wo.read()["items"]["L1"]["merged_at"] == 0.0  # the bug: still waiting

    fetched = []
    monkeypatch.setattr(tp, "fetch_all_heads", lambda root: fetched.append(root))
    assert drv.watch_refs() is True
    _resolve_all()
    item = wo.read()["items"]["L1"]
    assert item["merged_at"] == T_MERGE and item["pr_state"] == "merged"
    assert fetched == []  # no network for the local look
    assert drv.refs_moved() == set()  # merged work is no longer watched


def test_a_merge_elsewhere_moves_no_ref_here_and_waits_for_the_network_look(repos):
    for memo in (drv._REF_TIPS, drv._LIVE_NAME, drv._REF_SEEN):
        memo.clear()
    drv._REF_MOVED.clear()
    _put(_item(repos))
    _resolve_all()
    drv.refs_moved()  # new to the watch: looked at once, not merged
    _merge(repos["hub"], "merge")  # merged and pushed from another clone
    assert drv.watch_refs() is False
    _forget_rate()
    _resolve_all()  # the network look, as before
    assert wo.read()["items"]["L1"]["merged_at"] == T_MERGE


def test_work_merged_before_the_watch_first_saw_it_is_looked_at_once(
    repos, monkeypatch
):
    """Seen in the scratch app: the merge came 2 s after the item appeared,
    before the watch noted the tips, so no tip moved and "Ready to review"
    stayed till the network look minutes later."""
    for memo in (drv._REF_TIPS, drv._LIVE_NAME, drv._REF_SEEN):
        memo.clear()
    drv._REF_MOVED.clear()
    other = _item(repos)
    other["id"] = "L0"
    _put(other)
    _resolve_all()
    drv.refs_moved()  # the watch has this repository's tips already
    work = repos["work"]
    _git(work, "checkout", "-q", "main")
    _git(work, "merge", "-q", "--no-ff", "-m", "Merge feat", "feat", at=T_MERGE)
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-q", "feat")
    drv.refs_moved()  # it moved, for L0; L1 is not there yet
    _put(_item(repos, own_commits=2))  # appears after it (its commits seen)
    wo.mutate(lambda d: d["items"].pop("L0", None))
    fetched = []
    monkeypatch.setattr(tp, "fetch_all_heads", lambda root: fetched.append(root))
    assert drv.watch_refs() is True  # new to the watch, though no tip moved
    _resolve_all()
    assert wo.read()["items"]["L1"]["merged_at"] == T_MERGE
    assert fetched == []


def test_the_nap_comes_back_early_when_a_live_branch_moves(monkeypatch):
    import asyncio as aio

    drv._WAKE.clear()
    seen = iter([False, False, True])
    monkeypatch.setattr(drv, "REF_EVERY_S", 0.01)
    monkeypatch.setattr(drv, "watch_refs", lambda: next(seen))
    t0 = time.monotonic()
    assert aio.run(drv.nap(30)) is True
    assert time.monotonic() - t0 < 5
    monkeypatch.setattr(drv, "watch_refs", lambda: False)
    assert aio.run(drv.nap(0.05)) is False
    # A pass asked for (wake: an action, a Yes on merged work) ends the nap
    # within seconds too, not at the next minute (judge 11, finding 2).
    drv.wake()
    t0 = time.monotonic()
    assert aio.run(drv.nap(30)) is True
    assert time.monotonic() - t0 < 5
    drv._WAKE.clear()


def test_the_autopilot_sees_work_its_agent_committed_after_a_merge(repos):
    """Judge 10, daily 4: after a merge by hand nothing is beyond the base;
    the session's own commits are still in its HEAD, so its work counts as
    committed (core.autopilot ``work_committed``)."""
    from types import SimpleNamespace

    from backend.web.core import autopilot_driver as apd

    work = repos["work"]
    inst = SimpleNamespace(lineage_id="L1")
    # Nothing known yet: open work noted nothing, and with no creation time
    # the branch's reflog is not read (core.git_ops ``_own_work_head``).
    assert apd._work_committed(inst, str(work)) is False
    _put(_item(repos, work_head=repos["head"], own_commits=2))
    _git(work, "checkout", "-q", "main")
    _git(work, "merge", "-q", "--no-ff", "-m", "Merge feat", "feat", at=T_MERGE)
    assert apd._work_committed(inst, str(work)) is True
    _git(work, "reset", "-q", "--hard", "origin/main")  # its commits are gone
    assert apd._work_committed(inst, str(work)) is False


def test_a_merge_its_row_saw_is_the_one_fact_when_nothing_here_can_answer(
    repos, monkeypatch
):
    """Judge 10, daily 7: the row read its pull request merged (gh), open
    work could not ask (no token) and git did not show it: "Landed" in one
    place, "Not merged yet" in another. The row's fact is taken; a pull
    request that answers open is believed over the row."""
    pr = "https://github.com/acme/app/pull/7"
    _put(_item(repos, pr_url=pr, merge_hint_at=1_790_000_000.0))
    _resolve_all()  # no GitHub, no gh: no pull request state came back
    item = wo.read()["items"]["L1"]
    assert item["merged_at"] == 1_790_000_000.0 and item["pr_state"] == "merged"

    async def github(path):
        return 200, {"state": "open", "head": {"sha": repos["head"]}}

    monkeypatch.setattr(drv, "_github", github)
    _put(_item(repos, id="L2", pr_url=pr, merge_hint_at=1_790_000_000.0))
    _forget_rate()
    _resolve_all()
    assert wo.read()["items"]["L2"]["merged_at"] == 0.0


class _Starting:
    """A session whose start is not done: its worktree is known already."""

    def __init__(self, repo, folder, started=False):
        class W:
            def GetRepoPath(self):
                return str(repo)

            def GetWorktreePath(self):
                return str(folder)

        self._git_worktree, self._started = W(), started

    def Started(self):
        return self._started

    def GetGitWorktree(self):
        if not self._started:
            raise RuntimeError("not started")
        return self._git_worktree

    def GetWorktreePath(self):
        return self._git_worktree.GetWorktreePath()


def test_a_starting_session_is_keyed_by_its_repository(repos, tmp_path, monkeypatch):
    folder = tmp_path / "wt"
    _git(repos["work"], "worktree", "add", "-q", "-b", "x", str(folder))
    live = {"a": _Starting(repos["work"], folder), "b": _Starting("", folder)}
    srv = type("S", (), {"ENGINE": type("E", (), {"instances": live})})
    monkeypatch.setattr(drv, "_server", lambda: srv)
    assert drv._repo_root("a") == str(repos["work"])
    assert drv._repo_root("b") == ""  # not known yet: asked again next time


def test_a_folder_kept_as_the_repository_is_put_right(repos, tmp_path):
    folder = tmp_path / "wt"
    _git(repos["work"], "worktree", "add", "-q", "-b", "x", str(folder))
    row = {"lineage_id": "L1", "title": "feat-work", "branch": "feat", "repo": "acme"}
    _put(_item(repos, repo_root=str(folder), slug=str(folder)))
    drv.sync([row], time.time(), roots={}, heads={}, signals={})
    got = wo.read()["items"]["L1"]
    assert os.path.realpath(got["repo_root"]) == os.path.realpath(repos["work"])
    assert got["slug"] == wo.project_key(str(repos["work"]))
