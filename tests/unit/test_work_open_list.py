"""Open work stays worth reading (wave 1.28, the lead's third review): no
work, no item; an agent's workers are part of its parent's work; a session
deleted with its branch is set aside; a closed folder with changes is open
work; many old unmerged items fold into one line, set aside at once; the
note back goes once, is retried, and finds a new session when its own can't
be reopened; open pull requests are asked often and at once when the list
is opened; the checker starts with no flags of its own."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.config import settings as settings_mod
from backend.web.core import work_open as wo
from backend.web.core import work_open_cards as cards_mod
from backend.web.core import work_open_driver as drv

NOW = 1_800_000_000.0
DAY = 86400.0


@pytest.fixture(autouse=True)
def _clean():
    settings_mod.invalidate()
    for memo in (drv._MERGE_NEXT, drv._PR_CACHE, drv._CONTAINS, drv._NEW_WORK):
        memo.clear()
    drv._OFFLINE.update(until=0.0, wait=0.0)
    getattr(drv, "_LOOK", {}).update(at=0.0, due=False)
    yield
    settings_mod.invalidate()


def _row(title, lid, branch=None, parent="", **more):
    out = {
        "title": title,
        "lineage_id": lid,
        "branch": branch or "b/" + title,
        "repo": "acme",
        "git_repo": True,
        "parent": parent,
    }
    out.update(more)
    return out


def _sync(rows, now, signals, closed=None, dirty=None, owns=None):
    return drv.sync(
        rows,
        now,
        roots={},
        heads={},
        signals=signals,
        closed=closed or {},
        dirty_of=dirty or {},
        owns=owns or {},
    )


def _listed(now=NOW, rows=None, done=False):
    return wo.listing(rows=rows or [], with_done=done, now=now)


# --------------------------------------------------------------------------- #
# 1, 2, 3. A realistic mix: 60 closed sessions, 25 workers, 6 real pieces
# --------------------------------------------------------------------------- #
def test_a_realistic_mix_lists_only_the_six_real_pieces():
    wo.mutate(lambda d: d.update(baseline_at=NOW - DAY))
    pieces = [_row("piece%d" % i, "P%d" % i) for i in range(6)]
    looks = [_row("look%d" % i, "S%d" % i) for i in range(60)]
    workers = [
        _row("worker%d" % i, "W%d" % i, parent="piece%d" % (i % 6)) for i in range(25)
    ]
    sig = {r["title"]: {"own": 2, "dirty": False, "base": "main"} for r in pieces}
    # A question, a look round, a review: nothing changed.
    sig.update({r["title"]: {"own": 0, "dirty": False, "base": "main"} for r in looks})
    # Workers fork from their parent's branch, and commit there.
    sig.update(
        {
            r["title"]: {"own": 1, "dirty": False, "base": "b/" + r["parent"]}
            for r in workers
        }
    )
    _sync(pieces + looks + workers, NOW, sig)
    first = _listed(rows=pieces + looks + workers)
    # While open, a session with nothing changed is only its row.
    assert sorted(i["id"] for i in first["items"]) == ["P%d" % i for i in range(6)]
    by_id = {i["id"]: i for i in first["items"]}
    assert by_id["P0"]["why"].endswith("5 workers still going")
    assert by_id["P5"]["why"].endswith("4 workers still going")
    rows = wo.overlay([dict(r) for r in pieces + looks + workers])
    assert all(r["work"] is None for r in rows if r["title"].startswith("look"))
    assert all(r["work"] is None for r in rows if r["title"].startswith("worker"))
    assert all(r["work"] for r in rows if r["title"].startswith("piece"))
    # Then the 60 close, and 15 workers close after their work went into the
    # parent's branch (an agent's tidy).
    still = workers[15:]
    owns = {"W%d" % i: False for i in range(15)}
    stats = _sync(pieces + still, NOW + 60, sig, owns=owns)
    data = wo.read()["items"]
    assert not [k for k in data if k.startswith("S")]  # no work, no item
    assert not [k for k in data if k in owns]
    assert stats["dropped"] == 75  # the 60, and the 15 tidied workers
    got = _listed(NOW + 60, rows=pieces + still)
    assert sorted(i["id"] for i in got["items"]) == ["P%d" % i for i in range(6)]
    assert got["counts"]["building"] == 6
    assert not [c for c in cards_mod.cards(NOW + 60) if c["kind"] == "live_check"]


def test_a_separate_worker_is_its_own_piece():
    parent = _row("lead", "P1")
    sep = _row("idea", "W1", parent="lead")
    sig = {
        "lead": {"own": 1, "dirty": False, "base": "main"},
        "idea": {"own": 1, "dirty": False, "base": "main"},  # off the base
    }
    _sync([parent, sep], NOW, sig)
    assert {i["id"] for i in _listed()["items"]} == {"P1", "W1"}


def test_a_worker_with_its_own_pull_request_is_listed():
    parent = _row("lead", "P1")
    w = _row("helper", "W1", parent="lead", pr_url="https://github.com/a/b/pull/3")
    sig = {
        "lead": {"own": 1, "dirty": False, "base": "main"},
        "helper": {"own": 1, "dirty": False, "base": "b/lead"},
    }
    _sync([parent, w], NOW, sig)
    assert {i["id"] for i in _listed()["items"]} == {"P1", "W1"}


def test_when_the_parent_is_gone_a_worker_with_its_own_commits_is_kept():
    parent = _row("lead", "P1")
    w1 = _row("helper1", "W1", parent="lead")
    w2 = _row("helper2", "W2", parent="lead")
    sig = {
        "lead": {"own": 1, "dirty": False, "base": "main"},
        "helper1": {"own": 1, "dirty": False, "base": "b/lead"},
        "helper2": {"own": 1, "dirty": False, "base": "b/lead"},
    }
    _sync([parent, w1, w2], NOW, sig)
    # The parent closes; helper1 has commits the parent never took, helper2
    # (also closed) had all of its in the parent's branch.
    _sync([w1], NOW + 60, sig, owns={"W1": True, "W2": False})
    data = wo.read()["items"]
    assert "W2" not in data and data["W1"]["worker_of"] == ""
    assert {i["id"] for i in _listed(NOW + 60, rows=[w1])["items"]} == {"P1", "W1"}


def test_deleted_with_its_branch_is_set_aside_and_a_workers_leaves():
    a = _row("alpha", "A")
    w = _row("helper", "W", parent="alpha")
    sig = {
        "alpha": {"own": 3, "dirty": False, "base": "main"},
        "helper": {"own": 1, "dirty": False, "base": "b/alpha"},
    }
    _sync([a, w], NOW, sig)
    _sync([], NOW + 60, sig, closed={"A": {"wiped": True}, "W": {"wiped": True}})
    data = wo.read()["items"]
    assert "W" not in data
    assert data["A"]["deleted"] is True
    assert not _listed(NOW + 60)["items"]
    done = {i["id"]: i for i in _listed(NOW + 60, done=True)["items"]}
    assert (done["A"]["stage"], done["A"]["line"]) == ("done", wo.LINE_DELETED)
    assert "reopen" in done["A"]["actions"]
    # Set aside, never done (day-two audit): its line says so and it is
    # counted with the set-aside ones, where Reopen is.
    assert wo.LINE_DELETED == "Set aside: you deleted its session"
    assert [v["id"] for v in _listed(NOW + 60)["set_aside"]] == ["A"]


def test_a_deleted_session_whose_pull_request_is_open_stays_open_work():
    """Day-two audit: deleting a session whose pull request was still open
    called its work done. The pull request can still merge without the
    session: the work stays listed as open, and is still watched."""
    a = _row("alpha", "A", pr_url="https://github.com/acme/shop/pull/7")
    sig = {"alpha": {"own": 3, "dirty": False, "base": "main"}}
    _sync([a], NOW, sig)
    _sync([], NOW + 60, sig, closed={"A": {"wiped": True}})
    item = wo.read()["items"]["A"]
    assert item["deleted"] is True and item["pr_url"]
    listed = _listed(NOW + 60)
    assert [i["id"] for i in listed["items"]] == ["A"]
    assert listed["items"][0]["stage"] != "done"
    assert not listed["set_aside"]
    assert wo.pr_still_open(item, 0.0)
    # Closed on the forge: nothing is on its way any more, it is set aside.
    wo.mutate(lambda d: d["items"]["A"].update(pr_state="closed"))
    listed = _listed(NOW + 120)
    assert not listed["items"]
    assert [v["id"] for v in listed["set_aside"]] == ["A"]


def test_closed_with_changes_not_committed_is_open_work_and_says_so():
    a = _row("alpha", "A")
    sig = {"alpha": {"own": 0, "dirty": True, "base": "main"}}
    _sync([a], NOW, sig)
    item = wo.read()["items"]["A"]
    item["worktree"] = "/tmp/alpha-folder"
    wo.mutate(lambda d: d["items"]["A"].update(worktree="/tmp/alpha-folder"))
    _sync([], NOW + 60, sig, dirty={"/tmp/alpha-folder": True})
    got = _listed(NOW + 60)["items"]
    assert [(i["id"], i["line"]) for i in got] == [("A", wo.LINE_DIRTY_CLOSED)]
    # Cleaned up (or lost) before it closed: nothing left, no item.
    b = _row("beta", "B")
    _sync([b], NOW + 120, {"beta": {"own": 0, "dirty": True, "base": "main"}})
    _sync([], NOW + 180, {}, dirty={})
    assert "B" not in wo.read()["items"]


def test_work_that_landed_in_its_base_is_still_work_until_its_merge_is_found():
    """Found in the preview: after a merge the branch has nothing beyond its
    base, which must not read as "no work" (its merge would never be
    looked for)."""
    a = _row("alpha", "A")
    head = "a" * 40
    _sync([a], NOW, {"alpha": {"own": 1, "dirty": False, "base": "main"}})
    drv.sync(
        [a],
        NOW + 1,
        roots={},
        heads={"alpha": ("", head)},
        signals={"alpha": {"own": 1, "dirty": False, "base": "main"}},
        closed={},
        dirty_of={},
        owns={},
    )
    assert wo.read()["items"]["A"]["work_head"] == head
    # Merged into main: nothing beyond the base now, same head.
    landed = {"alpha": {"own": 0, "dirty": False, "base": "main"}}
    drv.sync(
        [a],
        NOW + 60,
        roots={},
        heads={"alpha": ("", head)},
        signals=landed,
        closed={},
        dirty_of={},
        owns={},
    )
    assert wo.visible(wo.read()["items"]["A"])
    # And it stays through its session closing.
    drv.sync(
        [], NOW + 120, roots={}, heads={}, signals={}, closed={}, dirty_of={}, owns={}
    )
    assert wo.visible(wo.read()["items"]["A"])
    # Reset away to another commit with nothing of its own: no work.
    b = _row("beta", "B")
    drv.sync(
        [b],
        NOW,
        roots={},
        heads={"beta": ("", head)},
        signals={"beta": {"own": 1, "dirty": False, "base": "main"}},
        closed={},
        dirty_of={},
        owns={},
    )
    drv.sync(
        [b],
        NOW + 60,
        roots={},
        heads={"beta": ("", "b" * 40)},
        signals={"beta": {"own": 0, "dirty": False, "base": "main"}},
        closed={},
        dirty_of={},
        owns={},
    )
    assert not wo.visible(wo.read()["items"]["B"])


# --------------------------------------------------------------------------- #
# 5. Many old unmerged: folded, counted apart, set aside at once (undo)
# --------------------------------------------------------------------------- #
def _old(n, age=8 * DAY):
    def apply(d):
        d["baseline_at"] = NOW - 30 * DAY
        for i in range(n):
            d["items"]["O%d" % i] = {
                "id": "O%d" % i,
                "title": "old%d" % i,
                "created_at": NOW - age,
                "session_open": False,
                "has_work": True,
                "merged_at": 0.0,
            }

    wo.mutate(apply)


def test_more_than_eight_old_unmerged_are_marked_old_and_counted_apart():
    _old(12)
    wo.mutate(
        lambda d: d["items"].__setitem__(
            "N",
            {"id": "N", "title": "new", "created_at": NOW - 60, "has_work": True},
        )
    )
    got = _listed()
    old = [i for i in got["items"] if i["old"]]
    assert len(old) == 12 and got["counts"]["old"] == 12
    assert got["counts"]["building"] == 1  # only the new one on the door


def test_a_few_old_ones_are_not_folded():
    _old(5)
    got = _listed()
    assert not [i for i in got["items"] if i["old"]] and got["counts"]["old"] == 0
    assert got["counts"]["building"] == 5


@pytest.fixture
def client(monkeypatch):
    from backend.web.core import auth, guests
    from backend.web.routes import work_open as routes

    async def yes(scope):
        return True

    monkeypatch.setattr(guests, "scope_guest", lambda req: None)
    monkeypatch.setattr(auth, "may_configure", yes)
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def test_set_aside_several_at_once_and_undo(client):
    _old(10)
    ids = ["O%d" % i for i in range(10)] + ["nope"]
    r = client.post("/api/work-open/set_aside", json={"ids": ids})
    body = r.json()
    assert r.status_code == 200 and len(body["done"]) == 10
    assert body["refused"] == {"nope": "no such work"}
    assert not wo.listing(rows=[])["items"]
    undo = body["undo"]
    assert undo["path"] == "/api/work-open/reopen"
    r = client.post(undo["path"], json=undo["json"])
    assert r.status_code == 200 and len(r.json()["done"]) == 10
    assert len(wo.listing(rows=[])["items"]) == 10
    assert client.post("/api/work-open/works", json={"ids": ["O1"]}).status_code == 400


# --------------------------------------------------------------------------- #
# 6, 7. The note back: once, retried, a new session, else a card
# --------------------------------------------------------------------------- #
def _noted(**more):
    item = {
        "id": "L1",
        "title": "hooks",
        "branch": "b/hooks",
        "repo_root": "/tmp/acme",
        "program": "claude",
        "merged_at": NOW - 9000,
        "has_work": True,
        "session_open": False,
        "check": {"state": "failed", "detail": "Retries never start."},
        "answer": {"op": "wrong", "note": "fix the retries", "at": NOW, "sent": False},
    }
    item.update(more)
    wo.mutate(lambda d: d["items"].__setitem__("L1", item))


def test_the_note_goes_once_when_the_action_and_a_pass_race(monkeypatch):
    _noted()
    calls = []

    async def slow(item):
        calls.append(item["id"])
        await asyncio.sleep(0.2)  # a reopen takes seconds
        return {"told": "sent", "reopened": True}

    monkeypatch.setattr(drv, "deliver_wrong", slow)

    async def both():
        return await asyncio.gather(
            drv.after_action("L1", "wrong"), drv.deliver_note("L1")
        )

    got = asyncio.run(both())
    assert calls == ["L1"]
    assert sorted(bool(g) for g in got) == [False, True]
    assert wo.read()["items"]["L1"]["answer"]["sent"] is True


def test_a_claim_left_by_a_crash_is_taken_over_after_two_minutes():
    _noted()
    now = time.time()
    assert wo.claim_note("L1", now) is not None
    assert wo.claim_note("L1", now + 30) is None
    assert wo.claim_note("L1", now + wo.CLAIM_S + 1) is not None


def test_a_note_that_cant_go_is_retried_at_1_5_15_minutes_then_a_card(
    monkeypatch, tmp_path
):
    _noted()
    # Its repository is here: trying again can work.
    wo.mutate(lambda d: d["items"]["L1"].update(repo_root=str(tmp_path)))

    async def fails(item):
        return {"told": "", "reason": "its agent is paused"}

    monkeypatch.setattr(drv, "deliver_wrong", fails)
    t = time.time()
    waits = []
    for _ in range(3):
        asyncio.run(drv.deliver_note("L1", t))
        nxt = wo.read()["items"]["L1"]["answer"]["next_try_at"]
        waits.append(round(nxt - t))
        assert asyncio.run(drv.deliver_note("L1", nxt - 1)) == {}  # not due
        t = nxt
    assert waits == [60, 300, 900]
    asyncio.run(drv.deliver_note("L1", t))
    item = wo.read()["items"]["L1"]
    assert item["answer"]["stuck"] == "its agent is paused"
    got = wo.decide(item, {"kind": "runs"}, None, t)
    assert (got["stage"], got["line"], got["code"]) == (
        "you",
        wo.LINE_NOTE_STUCK,
        "note_stuck",
    )
    card = cards_mod.live_card(item, t, got)
    assert card["headline"] == "Couldn't give your note to hooks"
    assert card["yes"]["label"] == "Try again"
    assert card["_acts"]["yes"][0]["path"] == "/api/work-open/L1/resend"
    assert "fix the retries" in card["folds"][0]["body"]
    # The note is kept; Try again starts over.
    wo.act("L1", "resend", now=t)
    answer = wo.read()["items"]["L1"]["answer"]
    assert answer["note"] == "fix the retries" and not answer["stuck"]
    assert wo.claim_note("L1", t + 1) is not None


def test_a_session_that_cant_be_reopened_goes_on_in_a_new_one(monkeypatch):
    _noted()

    async def gone(item):
        return {
            "told": "",
            "reason": "its session can't be reopened",
            "reopen_failed": True,
        }

    started = []

    async def fix(item, prompt):
        started.append((item["title"], prompt))
        return {"title": "hooks-fix"}

    monkeypatch.setattr(drv, "deliver_wrong", gone)
    monkeypatch.setattr(drv, "start_fix_session", fix)
    got = asyncio.run(drv.deliver_note("L1"))
    assert got["carried_to"] == "hooks-fix"
    assert "fix the retries" in started[0][1]
    item = wo.read()["items"]["L1"]
    assert item["carried_to"] == "hooks-fix" and item["answer"]["sent"]
    said = wo.decide(item, {"kind": "runs"}, None)
    assert "hooks-fix" in said["why"]
    # Its row is this work's row: same id, no second item.
    row = _row("hooks-fix", "NEW", branch="b/hooks-fix")
    _sync([row], NOW + 60, {"hooks-fix": {"own": 1, "dirty": False, "base": "main"}})
    items = wo.read()["items"]
    assert "NEW" not in items and items["L1"]["session_open"]
    assert items["L1"]["carried_lid"] == "NEW"
    stamped = wo.overlay([dict(row)])[0]
    assert stamped["work"]["id"] == "L1"
    # Renamed, it still carries this work on: no second item, no lost row.
    from backend.web.core import rename_stores

    rename_stores._work_open("hooks-fix", "hooks-again")
    row = _row("hooks-again", "NEW", branch="b/hooks-fix")
    assert wo.overlay([dict(row)])[0]["work"]["id"] == "L1"
    _sync([row], NOW + 90, {"hooks-again": {"own": 1, "dirty": False, "base": "main"}})
    assert "NEW" not in wo.read()["items"]


def test_when_no_new_session_can_start_either_the_note_is_kept_with_a_card(
    monkeypatch,
):
    _noted()

    async def gone(item):
        return {
            "told": "",
            "reason": "its session can't be reopened",
            "reopen_failed": True,
        }

    async def no_fix(item, prompt):
        return {"error": "a new session could not start: memory is low"}

    monkeypatch.setattr(drv, "deliver_wrong", gone)
    monkeypatch.setattr(drv, "start_fix_session", no_fix)
    asyncio.run(drv.deliver_note("L1"))
    item = wo.read()["items"]["L1"]
    assert "memory is low" in item["answer"]["stuck"]
    assert item["answer"]["note"] == "fix the retries"
    assert wo.decide(item, {"kind": "runs"}, None)["code"] == "note_stuck"


def test_the_new_session_starts_on_the_live_branch_through_the_normal_start(
    monkeypatch, tmp_path
):
    from backend.web.core import session_create
    from backend.web.core import test_plans as tp

    seen = {}

    async def create(payload, **kw):
        seen.update(payload)
        return JSONResponse({"title": payload["title"]}, status_code=202)

    monkeypatch.setattr(session_create, "create_requested", create)
    monkeypatch.setattr(tp, "resolve_live_branch", lambda root: "main")
    monkeypatch.setattr(drv, "_live_ref", lambda root, live: "origin/main")
    monkeypatch.setattr(drv, "fix_title", lambda item: "hooks-fix")
    got = asyncio.run(
        drv.start_fix_session(
            {"title": "hooks", "repo_root": str(tmp_path), "program": "codex"}, "P"
        )
    )
    assert got == {"title": "hooks-fix"}
    assert seen == {
        "title": "hooks-fix",
        "repo_path": str(tmp_path),
        "prompt": "P",
        "base_branch": "main",
        "base_ref": "origin/main",
        "program": "codex",
    }


# --------------------------------------------------------------------------- #
# 8. Timing
# --------------------------------------------------------------------------- #
def test_an_open_pull_request_is_asked_at_least_every_ten_minutes():
    t = NOW
    for _ in range(10):
        drv._merge_later("A", t, False, True)
        drv._merge_later("B", t, False, False)
    assert drv._MERGE_NEXT["A"][1] == drv.MERGE_EVERY_PR_MAX_S == 600
    assert drv._MERGE_NEXT["B"][1] == drv.MERGE_EVERY_MAX_S == 3600


def test_opening_the_list_looks_at_open_pull_requests_at_once(monkeypatch, client):
    asked = []

    async def fake(item, now=None):
        asked.append(item["id"])
        return {}

    monkeypatch.setattr(drv, "resolve_merge", fake)
    wo.mutate(
        lambda d: d["items"].update(
            {
                "A": {"id": "A", "pr_url": "https://github.com/a/b/pull/1"},
                "B": {"id": "B", "has_work": True},
            }
        )
    )
    now = time.time()
    drv._MERGE_NEXT.update({"A": (now + 500, 600), "B": (now + 500, 600)})
    drv._PR_CACHE["https://github.com/a/b/pull/1"] = (now + 300, 200, {"state": "open"})
    assert client.get("/api/work-open").status_code == 200
    assert drv._LOOK["due"] is True
    assert drv.look_now(now + 5) is False  # at most every 30 s
    asyncio.run(drv._resolve_merges(wo.all_items(), now, 8, look=True))
    assert asked == ["A"]  # the PR one, past its rate; not the fetch one
    assert "https://github.com/a/b/pull/1" not in drv._PR_CACHE


# --------------------------------------------------------------------------- #
# 9. The checker starts with no flags of its own
# --------------------------------------------------------------------------- #
def test_the_live_check_asks_verify_for_nothing_but_where_and_what(monkeypatch):
    sent = {}

    class Srv:
        ENGINE = type("E", (), {"instances": {}})()

        @staticmethod
        async def run_test_plan(pid, _req, body):
            sent.update(body)
            return JSONResponse({"session": "checker-1"}, status_code=200)

    monkeypatch.setattr(drv, "_server", lambda: Srv)
    monkeypatch.setattr(drv, "_mark_quiet", lambda title: None)
    monkeypatch.setattr(drv, "_plan_for", lambda item: ("p1", "", False))
    item = {"id": "L1", "title": "w", "merged_at": NOW, "session_open": False}
    asyncio.run(drv.start_check(item, {"kind": "runs", "where": "https://a.test"}))
    # No program, launch flags or permission switch: the checker is started
    # exactly as a Verify run is (the person's own flags for that CLI).
    assert set(sent) == {"environment", "notes", "walk"}


# --------------------------------------------------------------------------- #
# 10. Sent back leaves "failed" at once; you again only without a fix
# --------------------------------------------------------------------------- #
def _failed(**more):
    item = {
        "id": "F",
        "title": "webhook-retry",
        "merged_at": NOW - 3600,
        "has_work": True,
        "session_open": True,
        "head_sha": "a" * 40,
        "check": {
            "state": "failed",
            "detail": "Retries never start.",
            "at": NOW,
            "asked_at": NOW,  # Check now: a check runs, set up or not
        },
    }
    item.update(more)
    wo.mutate(lambda d: d["items"].__setitem__("F", item))


def _live_row(activity, since=0.0):
    return {
        "title": "webhook-retry",
        "lineage_id": "F",
        "status": "running",
        "activity": activity,
        "activity_since": since,
    }


def test_sent_back_leaves_failed_at_once_and_has_no_card():
    _failed()
    before = wo.decide(wo.get("F"), {"kind": "runs"}, None, NOW)
    assert before["stage"] == "failed" and "send_back" in wo.actions_for(
        wo.get("F"), before["stage"], before["code"]
    )
    wo.act("F", "send_back", now=NOW)  # pressed: nothing delivered yet
    item = wo.get("F")
    got = wo.decide(item, {"kind": "runs"}, None, NOW + 1)
    assert (got["stage"], got["line"]) == (
        "building",
        "Sent back: Retries never start.",
    )
    acts = wo.actions_for(item, got["stage"], got["code"])
    assert "send_back" not in acts and "wrong" not in acts  # no second press
    assert not [c for c in cards_mod.cards(NOW + 1) if c["kind"] == "live_check"]
    # The row says so too.
    row = wo.overlay([_live_row("idle")])[0]
    assert row["work"]["line"] == "Sent back: Retries never start."
    # Queued after a failed hand-over: still sent back, not failed.
    wo.note_handed("F", {"reason": "busy"}, NOW + 2)
    got = wo.decide(wo.get("F"), {"kind": "runs"}, None, NOW + 3)
    assert got["stage"] == "building" and got["line"].startswith(wo.LINE_SENT)


def test_being_fixed_once_its_agent_works_then_you_when_it_answers_without_a_fix():
    _failed(answer={"op": "wrong", "note": "it retries once", "at": NOW, "sent": False})
    wo.note_handed("F", {"told": "sent"}, NOW + 5)
    assert wo.get("F")["answer"]["sent_head"] == "a" * 40
    rows = [_row("webhook-retry", "F", branch="b/w")]
    sig = {"webhook-retry": {"own": 1, "dirty": False, "base": "main"}}
    heads = {"webhook-retry": ("", "a" * 40)}

    def sync_at(t, activity, since):
        drv.sync(
            [dict(rows[0], status="running", activity=activity, activity_since=since)],
            t,
            roots={},
            heads=heads,
            signals=sig,
            closed={},
            dirty_of={},
            owns={},
        )

    # Still settling right after the hand-over: sent back, no card.
    sync_at(NOW + 6, "idle", NOW + 4)
    got = wo.decide(wo.get("F"), {"kind": "runs"}, _live_row("idle", NOW + 4), NOW + 6)
    assert got["line"] == "Sent back: it retries once"
    assert drv._watching_notes(wo.all_items(), NOW + 6)
    sync_at(NOW + 10, "working", NOW + 9)
    got = wo.decide(wo.get("F"), {"kind": "runs"}, _live_row("working", NOW + 9))
    assert (got["stage"], got["line"]) == ("building", "Being fixed: it retries once")
    assert not drv._watching_notes(wo.all_items(), NOW + 11)
    # Its turn ends, same head: answered without a fix, a card.
    sync_at(NOW + 90, "idle", NOW + 80)
    item = wo.get("F")
    assert item["answer"]["finished_at"] == NOW + 90
    got = wo.decide(item, {"kind": "runs"}, None, NOW + 90)
    assert (got["stage"], got["line"], got["code"]) == (
        "you",
        "webhook-retry answered without a fix",
        "no_fix",
    )
    card = next(c for c in cards_mod.cards(NOW + 91) if c["kind"] == "live_check")
    assert card["headline"] == "webhook-retry answered without a fix"
    assert card["yes"]["label"] == "Send it back" and card["yes"]["note_optional"]
    assert card["_acts"]["yes"][0]["path"] == "/api/work-open/F/send_back"


def test_a_fix_committed_between_two_passes_is_not_answered_without_a_fix():
    """Walking the live round: the agent worked on the note, committed its
    fix and stopped. Until the next pass read its head, the row alone said
    "answered without a fix" (needs you, a card), and a quick turn read
    "Sent back" again after "Being fixed". Only the driver, with the head
    read fresh, says it finished without a fix."""
    _failed(answer={"op": "wrong", "note": "it retries once", "at": NOW, "sent": False})
    wo.note_handed("F", {"told": "sent"}, NOW + 5)
    wo.mutate(lambda d: d["items"]["F"]["answer"].__setitem__("worked_at", NOW + 30))
    item = wo.get("F")
    got = wo.decide(item, {"kind": "runs"}, _live_row("idle", NOW + 200), NOW + 210)
    assert (got["stage"], got["line"]) == ("building", "Being fixed: it retries once")
    got = wo.decide(item, {"kind": "runs"}, _live_row("idle", NOW + 8), NOW + 12)
    assert got["line"] == "Being fixed: it retries once"
    # The driver read the head: the same one, so no fix.
    wo.mutate(lambda d: d["items"]["F"]["answer"].__setitem__("finished_at", NOW + 220))
    got = wo.decide(wo.get("F"), {"kind": "runs"}, _live_row("idle", NOW + 200))
    assert (got["stage"], got["code"]) == ("you", "no_fix")


def test_a_note_queued_behind_an_older_question_is_sent_back_not_you():
    """Seen in the preview: the session was already asking for a
    permission when the note came; the note waits behind it."""
    _failed(answer={"op": "wrong", "note": "off by a cent", "at": NOW, "sent": False})
    wo.note_handed("F", {"told": "queued"}, NOW + 5)
    asking = dict(_live_row("clarify", NOW - 300), ask={"text": "Allow uv add redis?"})
    got = wo.decide(wo.get("F"), {"kind": "runs"}, asking, NOW + 30)
    assert (got["stage"], got["line"]) == ("building", "Sent back: off by a cent")
    assert got["why"].startswith("Queued behind its question")
    # A question asked after the note is about the note: you.
    asking["activity_since"] = NOW + 40
    got = wo.decide(wo.get("F"), {"kind": "runs"}, asking, NOW + 50)
    assert got["stage"] == "you"


def test_a_new_commit_after_the_note_is_being_fixed_not_you():
    _failed(answer={"op": "wrong", "note": "fix it", "at": NOW, "sent": False})
    wo.note_handed("F", {"told": "sent"}, NOW + 5)
    wo.mutate(lambda d: d["items"]["F"].update(head_sha="b" * 40))
    got = wo.decide(wo.get("F"), {"kind": "runs"}, _live_row("idle", NOW + 90))
    assert (got["stage"], got["line"]) == ("building", "Being fixed: fix it")


def test_the_failed_cards_send_it_back_takes_an_optional_note():
    _failed()
    card = next(c for c in cards_mod.cards(NOW) if c["kind"] == "live_check")
    assert card["yes"]["label"] == "Send it back"
    assert card["yes"]["note_optional"] is True


# --------------------------------------------------------------------------- #
# 12. "Where does it run?" blocks nobody: last, never counted as waiting
# --------------------------------------------------------------------------- #
def test_the_project_question_comes_after_every_other_card(monkeypatch):
    from backend.web.core import decisions as dec

    _failed(slug="acme", project="acme")
    proj = next(c for c in cards_mod.cards(NOW) if c["kind"] == "project_production")
    assert proj["band"] == "yours"
    live = next(c for c in cards_mod.cards(NOW) if c["kind"] == "live_check")
    waiting = dict(live, id="w1", kind="device_takes", band="blocked", since=NOW + 50)
    check = dict(live, id="c1", band="to_check", since=NOW + 60)
    older = dict(proj, since=NOW - 9999)
    got = dec.build([], [], now=NOW, cards_in=[older, waiting, live, check])
    kinds = [c["id"] for c in got]
    assert kinds[-1] == older["id"]
    assert [c["band"] for c in got].count("blocked") == 1
