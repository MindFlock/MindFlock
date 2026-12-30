"""The Outbox (``backend.web.core.outbox.build``) — pure.

One place for "what's waiting on me / what is shipping / what shipped", for
every session, de-duplicated on (repo, branch) so a duplicated window is one
row named after the window that drives it.
"""

from __future__ import annotations

from backend.web.core import outbox
from backend.web.core import team_runs as tr

NOW = 200_000.0
TODAY = NOW - 3600


def _row(title, **kw):
    base = {
        "title": title,
        "repo": "quickpay",
        "branch": "feature/" + title,
        "activity": "working",
        "activity_since": NOW - 60,
        "diff_stat": {"files": 5, "additions": 210, "deletions": 32},
    }
    base.update(kw)
    return base


def _run(*tasks, **kw):
    base = {
        "id": "r_abc123",
        "name": "Q4 payments",
        "policy": {"lane": "pr"},
        "tasks": list(tasks),
    }
    base.update(kw)
    return tr._normalize(base)


def _build(rows=(), runs=(), ap=None, group="all", verify=None):
    return outbox.build(
        list(rows),
        list(runs),
        dict(ap or {}),
        now=NOW,
        today_start=TODAY,
        group=group,
        verify=verify,
    )


def test_a_dialog_waits_on_you_for_any_session():
    out = _build([_row("web-dark-mode", activity="clarify", activity_since=NOW - 9)])
    (w,) = out["groups"]["waiting"]
    assert w["kind"] == "prompt" and w["run"] is None
    assert w["key"] == "quickpay::feature/web-dark-mode"
    assert w["actions"] == ["answer", "open"]
    assert out["counts"]["waiting"] == 1


def test_an_ask_first_lane_shows_what_you_are_approving():
    rec = {
        "state": "done",
        "depth": "agent",
        "lane": "commit",
        "ask_first": True,
        "message": "web: add a dark theme toggle\n\nbody",
        "updated": NOW - 30,
    }
    out = _build([_row("web-dark-mode", activity="idle")], ap={"web-dark-mode": rec})
    (w,) = out["groups"]["waiting"]
    assert w["kind"] == "approve" and w["step"] == "commit"
    # The FULL message: an edit of a multi-line message keeps its body.
    assert w["preview"] == {
        "commit_message": "web: add a dark theme toggle\n\nbody",
        "pr_title": None,
        "files": 5,
        "add": 210,
        "del": 32,
    }
    assert w["actions"] == ["ship", "diff", "edit_message"]


def test_an_approval_never_previews_a_placeholder_as_the_message():
    # A run arms its members with the task line as a PLACEHOLDER
    # (message_auto), replaced at commit time by one written from the diff —
    # found driving a real server: the card showed "Write the delta notes" as
    # the commit message, which is not what gets committed. Only a person's
    # message is previewed; the UI then says it is written from the diff.
    rec = {
        "state": "done",
        "depth": "agent",
        "lane": "pr",
        "ask_first": True,
        "message": "Write the delta notes",
        "message_auto": True,
        "updated": NOW - 30,
    }
    out = _build([_row("web-dark-mode", activity="idle")], ap={"web-dark-mode": rec})
    (w,) = out["groups"]["waiting"]
    assert w["preview"]["commit_message"] is None
    assert w["preview"]["pr_title"] is None


def test_a_pr_lane_held_at_commit_approves_the_push():
    rec = {
        "state": "done",
        "depth": "commit",
        "lane": "pr",
        "ask_first": True,
        "message": "m",
    }
    out = _build([_row("x", activity="idle")], ap={"x": rec})
    (w,) = out["groups"]["waiting"]
    # The PR is filled from the branch's commits when it opens: no title is
    # promised unless someone set one.
    assert w["step"] == "push" and w["preview"]["pr_title"] is None
    out = _build([_row("x", activity="idle")], ap={"x": dict(rec, pr_title="T")})
    assert out["groups"]["waiting"][0]["preview"]["pr_title"] == "T"


def test_a_model_written_subject_is_not_previewed_as_this_works_message():
    rec = {
        "state": "done",
        "depth": "agent",
        "lane": "commit",
        "ask_first": True,
        "message": "auth: fix token refresh race",
        "message_written": True,
        "started": NOW - 99,
    }
    out = _build([_row("x", activity="idle")], ap={"x": rec})
    (w,) = out["groups"]["waiting"]
    assert w["preview"]["commit_message"] is None
    assert w["armed_at"] == NOW - 99


def test_shipping_and_shipped_today():
    ap = {
        "a": {
            "state": "running",
            "depth": "pr",
            "step": "pr",
            "lane": "pr",
            "note": "",
        },
        "b": {
            "state": "done",
            "depth": "pr",
            "step": "pr",
            "url": "https://github.com/q/q/pull/318",
            "message": "refunds: retry webhooks with exponential backoff",
            "updated": NOW - 60,
        },
        "c": {
            "state": "done",
            "depth": "pr",
            "step": "pr",
            "url": "u",
            "updated": TODAY - 5,
        },
    }
    rows = [
        _row("a", activity="idle"),
        _row("b", activity="idle", merge_state={"state": "OPEN", "checks": "ok"}),
        _row("c", activity="idle"),
    ]
    out = _build(rows, ap=ap, verify=lambda r: {"id": "plan-" + r["title"]})
    (s,) = out["groups"]["shipping"]
    assert s == {
        "key": "quickpay::feature/a",
        "title": "a",
        "run": None,
        "step": "make_pr",
        "note": "opening PR",
        "lane": "pr",
        "text": None,
    }
    (done,) = out["groups"]["shipped"]  # c shipped yesterday
    assert done["pr_url"] == "https://github.com/q/q/pull/318"
    assert done["pr_state"] == "open" and done["checks"] == "pass"
    assert done["commit_subject"].startswith("refunds:")
    assert done["verify"] == {"id": "plan-b"}


def test_a_duplicated_window_ships_as_one_row_but_asks_for_itself():
    """A Duplicate session runs its own agent on the driver's branch: what
    ships is one row named after the driver, but each window that asks is
    waiting (live run: the copy's ask was hidden, and a key meant for its
    card answered the driver's)."""
    rows = [
        _row("foo-copy", branch="feat/x", activity="clarify"),
        _row("foo", branch="feat/x", activity="clarify"),
    ]
    ap = {"foo": {"state": "running", "depth": "pr", "step": ""}}
    out = _build(rows, ap=ap)
    assert sorted(w["title"] for w in out["groups"]["waiting"]) == ["foo", "foo-copy"]
    rows = [
        _row("foo-copy", branch="feat/x", activity="idle"),
        _row("foo", branch="feat/x", activity="idle"),
    ]
    out = _build(rows, ap=ap)
    assert out["groups"]["waiting"] == []
    shipped_titles = [
        x["title"] for g in ("shipping", "shipped") for x in out["groups"][g]
    ]
    assert "foo-copy" not in shipped_titles


def test_run_escalations_queue_and_group_filter():
    run = _run(
        {
            "id": "t1",
            "title": "jira-PAY-419",
            "state": "needs_you",
            "reason": "ship_halted",
            "detail": "mypy failed twice",
        },
        {
            "id": "t2",
            "kind": "ticket",
            "ticket_id": "PAY-421",
            "text": "Stripe 2026-09",
            "state": "queued",
        },
        {"id": "t3", "title": "jira-PAY-412", "state": "failed", "detail": "Jira 502"},
    )
    rows = [_row("jira-PAY-419", activity="idle"), _row("own", activity="clarify")]
    out = _build(rows, runs=[run])
    kinds = {w["title"]: w["kind"] for w in out["groups"]["waiting"]}
    assert kinds == {
        "jira-PAY-419": "ship_halted",
        "jira-PAY-412": "failed",
        "own": "prompt",
    }
    halted = next(w for w in out["groups"]["waiting"] if w["kind"] == "ship_halted")
    assert halted["reason"] == "mypy failed twice"
    assert halted["run"] == {"id": "r_abc123", "name": "Q4 payments", "task": "t1"}
    assert halted["actions"] == ["retry", "open", "skip"]
    (q,) = out["groups"]["queued"]
    assert q["run"] == {"id": "r_abc123", "name": "Q4 payments", "task": "t2"}
    assert q["ref"] == "PAY-421" and q["text"] == "Stripe 2026-09"
    only = _build(rows, runs=[run], group="r_abc123")
    assert {w["title"] for w in only["groups"]["waiting"]} == {
        "jira-PAY-419",
        "jira-PAY-412",
    }
    own = _build(rows, runs=[run], group="own")
    assert [w["title"] for w in own["groups"]["waiting"]] == ["own"]
    assert own["groups"]["queued"] == []


def test_a_run_member_on_a_dialog_is_listed_once():
    run = _run({"id": "t1", "title": "m", "state": "needs_you", "reason": "prompt"})
    out = _build([_row("m", activity="clarify")], runs=[run])
    assert [w["kind"] for w in out["groups"]["waiting"]] == ["prompt"]


def test_a_budget_pause_asks_to_raise_it():
    run = _run(
        {"id": "t1", "title": "m", "state": "working"},
        paused=True,
        pause_reason="budget",
        budget_usd=20,
    )
    (w,) = _build([], runs=[run])["groups"]["waiting"]
    assert w["kind"] == "budget" and w["reason"] == "Q4 payments hit $20.00"
    assert w["actions"] == ["raise_budget", "stop"]


def test_finished_groups_leave_a_summary_card_for_a_week():
    run = _run(
        {"id": "t1", "title": "m", "state": "shipped"},
        state="done",
        finished_at=NOW - 100,
    )
    run["summary"] = {"text_md": "## Q4 payments\n"}
    out = _build([], runs=[run])
    assert out["summaries"] == [
        {
            "run": "r_abc123",
            "name": "Q4 payments",
            "state": "done",
            "finished_at": NOW - 100,
            "text_md": "## Q4 payments\n",
        }
    ]
    old = _run(
        {"id": "t1", "state": "shipped"}, state="done", finished_at=NOW - 8 * 86400
    )
    old["summary"] = {"text_md": "x"}
    assert _build([], runs=[old])["summaries"] == []


def test_counts_match_what_each_group_shows():
    run = _run({"id": "t1", "kind": "ticket", "ticket_id": "P-1", "state": "queued"})
    out = _build([_row("a", activity="clarify")], runs=[run])
    assert out["counts"] == {k: len(v) for k, v in out["groups"].items()}


def test_items_say_what_the_work_is_and_shipped_rows_count_files():
    run = _run(
        {
            "id": "t1",
            "title": "jira-PAY-412",
            "text": "Retry refund webhooks",
            "state": "shipped",
            "finished_at": NOW - 5,
            "pr_url": "u",
        },
    )
    out = _build(
        [_row("jira-PAY-412", activity="idle"), _row("own", activity="clarify")],
        runs=[run],
    )
    (shipped,) = out["groups"]["shipped"]
    assert shipped["text"] == "Retry refund webhooks" and shipped["files"] == 5
    (own,) = out["groups"]["waiting"]
    assert own["text"] is None


def test_a_commit_approval_counts_what_will_be_committed():
    """Live L7: the card said "3 files +3" for a one-file change — the total
    since the fork point also counted local base commits never pushed. A
    commit approval shows the working tree's change."""
    rec = {"state": "done", "depth": "agent", "lane": "commit", "ask_first": True}
    ds = {
        "files": 3,
        "additions": 3,
        "deletions": 0,
        "uncommitted": {"files": 1, "additions": 1, "deletions": 0},
    }
    out = _build([_row("x", activity="idle", diff_stat=ds)], ap={"x": rec})
    p = out["groups"]["waiting"][0]["preview"]
    assert (p["files"], p["add"], p["del"]) == (1, 1, 0)


def test_a_budget_pause_leaves_no_row_once_its_run_has_finished():
    # The cap was reached while a member was still working; the run paused
    # (no new starts) and the member then shipped. Every task terminal, the
    # planner finishes the run — but nothing un-pauses it, and "Q4 payments
    # hit $20.00 — Raise budget / Stop" used to sit in the bell for a run that
    # was already done, for as long as the run record is kept.
    run = _run({"id": "t1", "title": "m", "state": "working"}, budget_usd=20)
    tr.apply(run, {"op": "pause", "reason": "budget"}, NOW - 600)
    tr.apply(run, tr._to(run["tasks"][0], "shipped", finished_at=NOW - 300), NOW - 300)
    for act in tr.plan_actions(run, {"tasks": {}, "cost": 21.0}, NOW - 200):
        tr.apply(run, act, NOW - 200)
    assert run["state"] in tr.RUN_FINISHED
    kinds = [w["kind"] for w in _build([], runs=[run])["groups"]["waiting"]]
    assert "budget" not in kinds


def test_a_verify_checker_asking_is_not_waiting_on_you():
    # A checker (hidden_by "verify") is kept off the rail and never pops the
    # ask pop-up; a dialog on its screen or a reply ending on a question was
    # still a waiting row, about a window nowhere to be seen.
    asking = {"kind": "question", "text": "Should I re-run it?", "ts": NOW - 5}
    rows = [
        _row("verify-sc-1-abc1234", hidden_by="verify", activity="clarify"),
        _row("verify-sc-2-abc1234", hidden_by="verify", activity="idle", asking=asking),
        _row("verify-foo", hidden_by="", activity="idle", asking=asking),
    ]
    waiting = _build(rows)["groups"]["waiting"]
    assert [w["title"] for w in waiting] == ["verify-foo"]


# --- To-dos of Your list that wait on the person ---------------------------- #
def test_a_to_do_waiting_for_approval_is_a_waiting_row():
    """Needs you said "Nothing needs you" while a publish to production
    waited for the person's Approve in Your list. Such a to-do is a waiting
    row now, so the badge, the tab, the bell, the deck and the phone count
    it like any other."""
    from backend.web.addons.todo import store

    t = NOW
    approval = {
        "id": "w4",
        "text": "Publish the pricing rules to production",
        "wait": {"state": "met", "met_at": t - 60},
        "approval": {"what": "publish the pricing rules"},
    }
    assert store.waits_on_person(approval, t) == "approval"
    out = outbox.build(
        [],
        [],
        {},
        now=NOW,
        today_start=TODAY,
        todos=[
            {
                "id": "w4",
                "text": approval["text"],
                "why": "approval",
                "what": "publish the pricing rules",
                "since": t - 60,
            }
        ],
    )
    (row,) = out["groups"]["waiting"]
    assert row["kind"] == "todo" and row["title"] == "" and row["key"] == "todo::w4"
    assert row["text"] == "Publish the pricing rules to production"
    assert row["reason"] == "Waits for your approval: publish the pricing rules"
    assert row["actions"] == ["open_list"]
    assert row["todo"] == {
        "id": "w4",
        "why": "approval",
        "what": "publish the pricing rules",
    }
    assert out["counts"]["waiting"] == 1


def test_which_to_dos_wait_on_the_person():
    from backend.web.addons.todo import store

    t = NOW
    plain = {"id": "a", "text": "Renew the certificate", "kind": "needs_you"}
    waiting = {"id": "b", "text": "x", "wait": {"state": "waiting"}}
    flagged = {
        "id": "c",
        "text": "x",
        "wait": {"state": "waiting", "flagged_at": t - 5},
    }
    checking = {
        "id": "d",
        "text": "x",
        "wait": {"state": "met"},
        "check": {"state": "working"},
        "approval": {"what": "y", "approved_at": t},
    }
    stopped = {
        "id": "e",
        "text": "x",
        "wait": {"state": "met"},
        "check": {"state": "stopped"},
    }
    declined = {
        "id": "f",
        "text": "x",
        "wait": {"state": "met"},
        "approval": {"what": "y", "declined_at": t},
    }
    early = {
        "id": "g",
        "text": "x",
        "wait": {"state": "waiting"},
        "approval": {"what": "y"},
    }
    done = {
        "id": "h",
        "text": "x",
        "done": True,
        "wait": {"state": "met"},
        "approval": {"what": "y"},
    }
    assert store.waits_on_person(plain, t) == ""  # the person's own: nothing is stopped
    assert store.waits_on_person(waiting, t) == ""  # MindFlock is handling it
    assert store.waits_on_person(flagged, t) == "trouble"
    assert store.waits_on_person(checking, t) == ""  # an agent is on it
    assert store.waits_on_person(stopped, t) == "trouble"
    assert store.waits_on_person(declined, t) == ""  # "I'll do it myself"
    assert store.waits_on_person(early, t) == ""  # the event has not happened yet
    assert store.waits_on_person(done, t) == ""
