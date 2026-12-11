"""The Workflow report's "Sent back" card (core/rework.py).

* the pure summary: hand-counted weeks, the small-sample rule, the week
  boundaries, the round rule (an acceptance counts once per round of work),
  one rejection per Verify run, repos and notes;
* the store: append / read / rename, the conftest redirect;
* every recording site records exactly one event, and the action still works
  when recording raises: Ready to check's Send back / Looks good, Verify's
  confirm route, a person's Fail and last Pass on a walkthrough, a route's
  Verified, a PR merging;
* ``GET /api/workflow/sent-back``.
"""

from __future__ import annotations

import os

import pytest
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import workflow
from backend.web.core import rename as _rename
from backend.web.core import rework as RW
from backend.web.core import test_plans as T

NOW = 1_800_000_000.0
DAY = 86400.0
WEEK = 7 * DAY


def ev(kind, days_ago, session="s1", repo="/r/app", branch="", **kw):
    """One record ``days_ago`` before NOW. A distinct branch per call unless
    given, so the round rule leaves acceptances alone."""
    ev.n += 1
    row = {
        "ts": NOW - days_ago * DAY,
        "kind": kind,
        "session": session,
        "repo": repo,
        "branch": branch or "b%d" % ev.n,
    }
    row.update(kw)
    return row


ev.n = 0


# --------------------------------------------------------------------------- #
# The summary (pure)
# --------------------------------------------------------------------------- #
def test_the_summary_counts_this_week_and_last_by_hand():
    rows = (
        # This week: 3 sent back of 10 judged.
        [ev("sent_back", 1), ev("not_verified", 2), ev("step_failed", 6.5)]
        + [ev("looks_good", d) for d in (0.5, 1, 2, 3)]
        + [ev("verified", 4), ev("merged", 5), ev("merged", 6)]
        # Last week: 1 of 6.
        + [ev("sent_back", 8)]
        + [ev("looks_good", d) for d in (8, 9, 10, 11, 12)]
    )
    s = RW.summary(rows, NOW)
    cur, prev = s["current"], s["previous"]
    assert (cur["rejected"], cur["accepted"], cur["judged"]) == (3, 7, 10)
    assert cur["rate"] == pytest.approx(0.3) and cur["enough"]
    assert (prev["rejected"], prev["judged"]) == (1, 6)
    assert prev["rate"] == pytest.approx(1 / 6)
    # 30% vs 17%: up 13 points, on a meaningful sample → advice.
    assert s["trend"] == "up" and s["advise"] is True
    assert len(s["weeks"]) == 8
    assert [w["judged"] for w in s["weeks"]] == [0, 0, 0, 0, 0, 0, 6, 10]
    assert s["total"] == {"rejected": 4, "accepted": 12, "judged": 16}


def test_one_of_one_is_not_a_share_and_draws_no_trend():
    s = RW.summary([ev("sent_back", 1), ev("looks_good", 9)], NOW)
    assert s["current"]["rate"] == 1.0
    assert s["current"]["enough"] is False
    assert s["trend"] == "too_little" and s["advise"] is False
    assert s["min_sample"] == RW.MIN_SAMPLE == 5


def test_trend_down_and_flat():
    this = [ev("sent_back", 1)] + [ev("looks_good", 1) for _ in range(9)]
    last_high = [ev("sent_back", 8) for _ in range(3)] + [
        ev("looks_good", 8) for _ in range(7)
    ]
    assert RW.summary(this + last_high, NOW)["trend"] == "down"
    last_same = [ev("sent_back", 8)] + [ev("looks_good", 8) for _ in range(9)]
    s = RW.summary(this + last_same, NOW)
    assert s["trend"] == "flat" and not s["advise"]


def test_week_boundaries():
    """Spans are [start, end): an event exactly at a span's start is in it,
    one a moment earlier is the week before's, one this very second is this
    week's, one older than 8 weeks is out."""
    rows = [
        ev("sent_back", 7.0),  # this week's first moment
        ev("sent_back", 7.001),  # last week's last
        ev("looks_good", 0.0),
        ev("sent_back", 56.0),  # the oldest week's first moment
        ev("sent_back", 56.001),  # out
    ]
    s = RW.summary(rows, NOW)
    assert (s["current"]["rejected"], s["current"]["accepted"]) == (1, 1)
    assert s["previous"]["rejected"] == 1 and s["previous"]["judged"] == 1
    assert s["weeks"][0]["rejected"] == 1
    assert s["total"]["judged"] == 4
    assert s["weeks"][-1]["end"] == NOW
    assert s["weeks"][0]["start"] == NOW - 8 * WEEK


def test_an_acceptance_counts_once_per_round_of_work():
    same = dict(repo="/r/app", branch="feat/x")
    rows = [
        ev("looks_good", 5, **same),
        ev("merged", 3, **same),  # its PR merging: the same round
        ev("verified", 2.5, **same),  # and a Verify on it
    ]
    s = RW.summary(rows, NOW)
    assert (s["current"]["accepted"], s["current"]["rejected"]) == (1, 0)
    # A rejection in between starts a new round: the next acceptance counts.
    rows = [
        ev("looks_good", 5, **same),
        ev("sent_back", 4, **same),
        ev("looks_good", 3, **same),
        ev("merged", 2, **same),
    ]
    s = RW.summary(rows, NOW)
    assert (s["current"]["accepted"], s["current"]["rejected"]) == (2, 1)
    # Past ROUND_S it is new work on the same branch.
    rows = [ev("looks_good", 40, **same), ev("looks_good", 20, **same)]
    assert RW.summary(rows, NOW)["total"]["accepted"] == 2
    # No branch: the session is the work.
    rows = [
        ev("looks_good", 3, session="a", repo="", branch=None),
        ev("merged", 2, session="a", repo="", branch=None),
    ]
    for r in rows:
        r["branch"] = ""
    assert RW.summary(rows, NOW)["total"]["accepted"] == 1


def test_two_rejections_of_one_verify_run_count_once():
    ref = "verify:sc-1:123.0"
    rows = [
        ev("step_failed", 2, ref=ref, note="Failed: the badge"),
        ev("not_verified", 1.9, ref=ref, note="still wrong"),
        ev("not_verified", 1, ref="verify:sc-1:456.0"),
    ]
    s = RW.summary(rows, NOW)
    assert s["current"]["rejected"] == 2
    # The note kept is the first rejection's: the dropped one is not counted.
    assert [n["note"] for n in s["notes"]] == ["Failed: the badge"]


def test_repos_and_notes():
    rows = [
        ev("sent_back", 1, repo="/r/api", note="the 404 is back"),
        ev("sent_back", 2, repo="/r/api", note="no tests"),
        ev("looks_good", 2, repo="/r/api"),
        ev("sent_back", 3, repo="/r/web"),
        ev("looks_good", 3, repo="/r/web"),
        ev("looks_good", 3, repo="/r/clean"),
    ]
    s = RW.summary(rows, NOW)
    assert [(r["name"], r["rejected"], r["judged"]) for r in s["repos"]] == [
        ("api", 2, 3),
        ("web", 1, 2),
    ]  # a repo nothing was sent back in is not a "most sent back" row
    assert [n["note"] for n in s["notes"]] == ["the 404 is back", "no tests"]
    assert s["notes"][0]["repo"] == "api" and s["notes"][0]["kind"] == "sent_back"


def test_nothing_judged():
    s = RW.summary([], NOW)
    assert s["total"]["judged"] == 0 and s["current"]["rate"] is None
    assert s["trend"] == "too_little" and s["repos"] == [] and s["notes"] == []


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_the_store_is_redirected_under_pytest(tmp_path):
    assert RW.path() == os.environ["MINDFLOCK_REWORK_FILE"]
    assert RW.path().startswith(str(tmp_path))


def test_record_read_and_rename():
    RW.record("sent_back", "old", repo="/r/a", note="x" * 900, now=NOW - 10)
    RW.record("looks_good", "other", note="ignored on an acceptance", now=NOW)
    with pytest.raises(ValueError):
        RW.record("reverted", "old")
    rows = RW.read()
    assert [r["kind"] for r in rows] == ["sent_back", "looks_good"]
    assert len(rows[0]["note"]) == RW.MAX_NOTE and "note" not in rows[1]
    assert oct(os.stat(RW.path()).st_mode & 0o777) == "0o600"
    RW.rename_session("old", "new")
    assert [r["session"] for r in RW.read()] == ["new", "other"]
    assert RW.read(since=NOW - 5)[0]["session"] == "other"


def test_a_torn_line_is_skipped():
    RW.record("sent_back", "a", now=NOW)
    with open(RW.path(), "a", encoding="utf-8") as f:
        f.write('{"ts": 1, "kind": "sent_ba')
    assert len(RW.read()) == 1


def test_the_rename_registry_moves_it():
    assert "rework.jsonl" in _rename.registered_files()
    RW.record("sent_back", "before", now=NOW)
    _rename._rename_stores("before", "after")
    assert RW.read()[0]["session"] == "after"


# --------------------------------------------------------------------------- #
# Recording sites
# --------------------------------------------------------------------------- #
@pytest.fixture
def broken(monkeypatch):
    """Recording raises at the bottom (the file write)."""

    def boom(row):
        raise OSError("disk full")

    monkeypatch.setattr(RW, "append", boom)


# --- Ready to check ------------------------------------------------------- #
from tests.unit.test_todo_review import (  # noqa: E402 — the card fixtures
    LIVE,
    _report,
    client,
    files,
    work,
)

_ = (client, files, work)  # fixtures, re-exported for this module


def _verdict(client, cid, verdict, note=None):
    body = {"verdict": verdict}
    if note is not None:
        body["note"] = note
    return client.post("/api/todo/review/%s/verdict" % cid, json=body)


def test_send_back_records_one_sent_back(client, work):
    cid = _report(client).json()["card"]["id"]
    r = _verdict(client, cid, "send_back", "the button is grey")
    assert r.status_code == 200, r.text
    rows = RW.read()
    assert len(rows) == 1
    row = rows[0]
    assert row["kind"] == "sent_back" and row["session"] == LIVE
    assert row["note"] == "the button is grey" and row["surface"] == "check"
    assert row["branch"] == "mindflock/" + LIVE and row["repo"]


def test_looks_good_records_one_acceptance_and_dismiss_none(client, work, monkeypatch):
    async def arm(title, payload=None):
        return JSONResponse({"ok": True})

    monkeypatch.setattr(server, "instance_fast_track", arm)
    cid = _report(client).json()["card"]["id"]
    assert _verdict(client, cid, "looks_good", "nice").status_code == 200
    rows = RW.read()
    assert [r["kind"] for r in rows] == ["looks_good"] and "note" not in rows[0]
    work[LIVE] = {"head": "f" * 40}
    cid = _report(client, summary="again").json()["card"]["id"]
    assert _verdict(client, cid, "dismiss").status_code == 200
    assert len(RW.read()) == 1


def test_send_back_still_works_when_recording_raises(client, work, broken):
    cid = _report(client).json()["card"]["id"]
    r = _verdict(client, cid, "send_back", "nope")
    assert r.status_code == 200, r.text
    assert r.json()["card"]["verdict"]["state"] == "sent_back"


# --- Verify --------------------------------------------------------------- #
A1 = {"id": "s1", "text": "Run it", "expect": "ok", "actor": "agent"}
H1 = {"id": "s3", "text": "Look at the page", "expect": "a badge", "actor": "human"}


def _plan(plan_id="sc-1", **over):
    plan = {
        "id": plan_id,
        "title": plan_id,
        "repo_root": "/repo",
        "branch": "feature/%s" % plan_id,
        "sha": "a" * 40,
        "tip_sha": "a" * 40,
        "live_branch": "main",
        "state": "generated",
        "origin": "manual",
        "generated_at": 100.0,
        "steps": [A1, H1],
        "runs": [],
        "run_session": "",
    }
    plan.update(over)
    return plan


def _needs_you(plan_id="sc-1"):
    T.upsert(_plan(plan_id))
    T.start_run(plan_id, plan_id, in_session=True, self_authored=True)
    T.adopt_reported_steps(plan_id, [A1, H1])
    return T.finish_run(plan_id, [dict(A1, result="pass", note="ok"), H1])


@pytest.fixture
def api():
    return TestClient(server.app)


def test_confirm_verified_records_verified(api):
    assert _needs_you()["runs"][-1]["outcome"] == "needs_you"
    assert (
        api.post("/api/test-plans/sc-1/confirm", json={"verified": True}).status_code
        == 200
    )
    rows = RW.read()
    assert [(r["kind"], r["surface"]) for r in rows] == [("verified", "verify")]
    assert rows[0]["repo"] == "/repo" and rows[0]["branch"] == "feature/sc-1"


def test_confirm_not_verified_records_not_verified_with_the_note(api):
    _needs_you()
    r = api.post(
        "/api/test-plans/sc-1/confirm",
        json={"verified": False, "note": "the badge is missing"},
    )
    assert r.status_code == 200, r.text
    rows = RW.read()
    assert [r["kind"] for r in rows] == ["not_verified"]
    assert rows[0]["note"] == "the badge is missing"
    assert rows[0]["ref"].startswith("verify:sc-1:")


def test_a_refused_confirm_records_nothing(api):
    T.upsert(_plan())
    r = api.post("/api/test-plans/sc-1/confirm", json={"verified": True})
    assert r.status_code == 409
    assert RW.read() == []


def test_confirm_still_works_when_recording_raises(api, broken):
    _needs_you()
    r = api.post("/api/test-plans/sc-1/confirm", json={"verified": False})
    assert r.status_code == 200, r.text
    assert T.get("sc-1")["runs"][-1]["outcome"] == "failed"


def _walk_plan():
    T.upsert(
        _plan(
            steps=[
                {"id": "h1", "text": "Open it", "actor": "human"},
                {"id": "h2", "text": "Click Save", "actor": "human"},
            ],
            state="due",
        )
    )


def test_a_persons_fail_records_one_step_failed(api):
    _walk_plan()
    r = api.post(
        "/api/test-plans/sc-1/result", json={"step_id": "h2", "result": "fail"}
    )
    assert r.status_code == 200, r.text
    # A second Fail on an already-failed checklist is not news.
    api.post(
        "/api/test-plans/sc-1/result",
        json={"step_id": "h1", "result": "fail", "note": "blank page"},
    )
    rows = RW.read()
    assert [r["kind"] for r in rows] == ["step_failed"]
    assert rows[0]["note"] == "Failed: Click Save"


def test_a_persons_last_pass_records_verified_once(api):
    _walk_plan()
    api.post("/api/test-plans/sc-1/result", json={"step_id": "h1", "result": "pass"})
    assert RW.read() == []
    api.post("/api/test-plans/sc-1/result", json={"step_id": "h2", "result": "pass"})
    assert [r["kind"] for r in RW.read()] == ["verified"]


def test_a_persons_fail_still_works_when_recording_raises(api, broken):
    _walk_plan()
    r = api.post(
        "/api/test-plans/sc-1/result", json={"step_id": "h2", "result": "fail"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["runs"][-1]["results"]["h2"]["result"] == "fail"


# --- A route's "Verified" -------------------------------------------------- #
def test_a_routes_verified_records_verified(monkeypatch):
    from backend.web.core import flight_driver as D
    from backend.web.core import flights as F

    _needs_you()
    flight = {"id": "f1", "session": "sc-1"}
    monkeypatch.setattr(F, "get", lambda fid: flight)
    monkeypatch.setattr(D, "_confirm_perch", lambda f, step: "sc-1")
    monkeypatch.setattr(D, "wake", lambda: None)
    assert D.operate("f1", "done", "verify-1", "looks right") is flight
    rows = RW.read()
    assert [(r["kind"], r["surface"]) for r in rows] == [("verified", "route")]
    assert T.get("sc-1")["runs"][-1]["outcome"] == "passed"


def test_a_routes_owed_verified_records_verified(monkeypatch):
    from backend.web.core import flight_driver as D

    _needs_you()
    monkeypatch.setattr(
        D, "_owed_perch_of", lambda f, sid: [{"plan": "sc-1", "title": "sc-1"}]
    )
    monkeypatch.setattr(D, "_plan_outcome", lambda pid: {})
    D._confirm_owed({"id": "f1"}, "ship", "")
    assert [r["kind"] for r in RW.read()] == ["verified"]


def test_a_routes_verified_still_works_when_recording_raises(monkeypatch, broken):
    from backend.web.core import flight_driver as D
    from backend.web.core import flights as F

    _needs_you()
    monkeypatch.setattr(F, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(D, "_confirm_perch", lambda f, step: "sc-1")
    monkeypatch.setattr(D, "wake", lambda: None)
    D.operate("f1", "done", "verify-1", "")
    assert T.get("sc-1")["runs"][-1]["outcome"] == "passed"


# --- A PR merging --------------------------------------------------------- #
class _Wt:
    def GetRepoPath(self):
        return "/repo/app"


class _Inst:
    Branch = "feat/merge-me"

    def GetGitWorktree(self):
        return _Wt()


def _merge_env(title="m1", new="MERGED"):
    return {
        "event": "session.pr_state_changed",
        "session": title,
        "old": "OPEN",
        "new": new,
        "ts": NOW,
        "data": {"url": "https://x/pull/1"},
    }


def test_a_merge_records_merged(monkeypatch):
    monkeypatch.setitem(server.ENGINE.instances, "m1", _Inst())
    RW.on_event(_merge_env())
    RW.on_event(_merge_env(new="CLOSED"))
    RW.on_event(_merge_env(title="peer::m1"))
    RW.on_event({"event": "session.stage_changed", "session": "m1"})
    rows = RW.read()
    assert len(rows) == 1
    assert rows[0]["kind"] == "merged" and rows[0]["surface"] == "pr"
    assert (rows[0]["repo"], rows[0]["branch"]) == ("/repo/app", "feat/merge-me")
    assert rows[0]["ts"] == NOW


def test_a_merge_never_raises(broken):
    RW.on_event(_merge_env())  # no exception
    RW.on_event(None)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# GET /api/workflow/sent-back
# --------------------------------------------------------------------------- #
def test_the_route(api, monkeypatch):
    import time as _time

    now = _time.time()
    for i in range(3):
        RW.record("sent_back", "a", branch="b%d" % i, note="n%d" % i, now=now - 3600)
    for i in range(7):
        RW.record("looks_good", "a", branch="g%d" % i, now=now - 3600)
    body = api.get("/api/workflow/sent-back").json()
    assert body["current"]["rejected"] == 3 and body["current"]["judged"] == 10
    assert len(body["weeks"]) == 8 and body["since"] is not None
    assert [n["note"] for n in body["notes"]] == ["n2", "n1", "n0"]
    assert len(api.get("/api/workflow/sent-back?weeks=4").json()["weeks"]) == 4


def test_the_route_never_500s(api, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bad file")

    monkeypatch.setattr(RW, "read", boom)
    r = api.get("/api/workflow/sent-back")
    assert r.status_code == 200 and r.json() == {"error": "bad file"}


def test_build_sent_back_is_empty_with_no_records():
    out = workflow.build_sent_back(now=NOW)
    assert out["since"] is None and out["total"]["judged"] == 0
