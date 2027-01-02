"""w200: one project's row (``core.project_rows``): the one status sentence
built from its sessions' states with no model call, the four steps to done,
and the list's order. The facts are invented."""

from __future__ import annotations

import pytest

from backend.web.core import project_rows as R

NOW = 2_000_000_000.0


def fact(**kw):
    base = {
        "working": False,
        "card": None,
        "unshipped": False,
        "pr": None,
        "merged_at": 0.0,
        "deployed_at": 0.0,
        "check": None,
        "verified": False,
        "live": None,
    }
    base.update(kw)
    return base


def row(facts, cards=(), finish=None, people=()):
    return R.row(
        "o-0123456789",
        "acme-web",
        facts,
        list(cards),
        [{"name": n} for n in people],
        NOW - 600,
        NOW,
        kept=False,
        finish=finish,
    )


def states(r):
    return [s["state"] for s in r["steps"]]


CARD = {
    "id": "c1",
    "hash": "#needs-you/a",
    "kind": "question",
    "text": "Which?",
    "since": NOW - 60,
}


@pytest.mark.parametrize(
    "facts,sentence,steps",
    [
        # the brief's own three examples
        (
            [
                fact(working=True),
                fact(working=True, unshipped=True),
                fact(card={"id": "c"}),
            ],
            # needs you is never in the sentence: "needs you: 1" stands by
            # the name
            "2 working · nothing merged yet",
            ["done", "now", "todo", "todo"],
        ),
        (
            [fact(unshipped=True, verified=True)],
            "Built and checked, ready to merge",
            ["done", "done", "now", "todo"],
        ),
        (
            [fact(merged_at=NOW - 7200)],
            "Done: merged 2 h ago",
            ["done", "done", "done", "skip"],
        ),
        # the rest of the table
        ([fact()], "Nothing built yet", ["now", "todo", "todo", "todo"]),
        # one session says it short (the lead: "1 session · working")
        ([fact(working=True)], "Working", ["now", "todo", "todo", "todo"]),
        (
            [fact(card={"id": "c"})],
            "Nothing built yet",
            ["now", "todo", "todo", "todo"],
        ),
        (
            [fact(working=True), fact()],
            "1 working · nothing built yet",
            ["now", "todo", "todo", "todo"],
        ),
        (
            [fact(unshipped=True)],
            "Built, not checked yet",
            ["done", "now", "todo", "todo"],
        ),
        (
            [fact(pr={"url": "u"})],
            "Built, not checked yet",
            ["done", "now", "todo", "todo"],
        ),
        (
            [fact(merged_at=NOW - 60), fact(unshipped=True)],
            "1 of 2 pieces merged",
            ["done", "done", "now", "todo"],
        ),
        (
            [fact(merged_at=NOW - 60, live=True)],
            "Merged, not shipped yet",
            ["done", "done", "done", "now"],
        ),
        (
            [fact(merged_at=NOW - 7200, deployed_at=NOW - 3600, live=True)],
            "Done: shipped 1 h ago",
            ["done", "done", "done", "done"],
        ),
        (
            [fact(merged_at=NOW - 60, check={"state": "failed"})],
            "The live check failed",
            ["done", "done", "done", "now"],
        ),
        ([], "No session open · nothing built yet", ["now", "todo", "todo", "todo"]),
    ],
)
def test_the_status_sentence_and_steps(facts, sentence, steps):
    r = row(facts)
    assert r["status"] == sentence
    assert states(r) == steps
    assert "…" not in r["status"]


def test_needs_you_links_to_its_oldest_card_and_orders_first():
    young = dict(CARD, id="c2", hash="#needs-you/b", since=NOW - 5)
    waiting = row([fact(card={"id": "c1"})], cards=[CARD, young])
    assert waiting["needs_you"] == 2 and waiting["needs_you_hash"] == "#needs-you/a"
    assert waiting["group"] == "you"
    working = row([fact(working=True)])
    idle = row([fact()])
    done = row([fact(merged_at=NOW - 60)])
    order = sorted([done, idle, working, waiting], key=R.sort_key)
    assert [r["group"] for r in order] == ["you", "working", "idle", "done"]


def test_done_folds_after_a_day_and_leaves_home():
    fresh = row([fact(merged_at=NOW - 3600)])
    old = row([fact(merged_at=NOW - 2 * 86400)])
    assert fresh["folded"] is False and fresh["live"] is True
    assert old["folded"] is True and old["live"] is False


def test_an_idle_project_with_no_change_for_a_week_folds_as_quiet():
    quiet = R.row("o-1", "acme", [fact()], [], [], NOW - 8 * 86400, NOW, kept=False)
    assert quiet["group"] == "idle" and quiet["folded"] and not quiet["live"]
    assert row([fact()])["folded"] is False


def test_reports_to_and_homes_line_say_the_same():
    r = row([fact(working=True)], people=["Dana"])
    assert r["reports_to"] == ["Dana"]
    line = R.now_line(r)
    assert line == {
        "id": r["id"],
        "name": "acme-web",
        "status": r["status"],
        "needs_you": 0,
        "needs_you_hash": "",
        "hash": "#projects/o-0123456789",
        "group": "working",
        "now": r["now"],
        "since": {"text": r["since"]["text"], "count": 0},
    }
    assert r["now"] == {"kind": "moving", "text": "a session is working", "moving": ""}


def test_a_finish_line_decides_done_when_there_is_one():
    merged = [fact(merged_at=NOW - 60)]
    open_line = row(merged, finish={"done": False, "since": 0})
    assert open_line["group"] == "idle" and not open_line["status"].startswith("Done")
    met = row(merged, finish={"done": True, "since": NOW - 120})
    assert met["status"] == "Done: finish line met 2 min ago"
    assert states(met) == ["done"] * 4


def test_what_is_left_in_plain_words():
    g = R.progress([fact(unshipped=True)], NOW)
    assert R.left(g, [{"text": "Invoices export", "state": "open"}]) == [
        "Invoices export",
        "Check it",
        "Merge it",
    ]
    assert R.left(R.progress([fact(merged_at=NOW)], NOW), []) == []


def test_now_says_moving_stuck_or_waiting_in_one_line():
    working = fact(working=True, title="csv", task="Add the CSV export. Then more.")
    assert row([working])["now"] == {
        "kind": "moving",
        "text": "csv is working: Add the CSV export",
        "moving": "",
    }
    routed = fact(
        working=True,
        title="csv",
        route={"n": 2, "total": 3, "step": "Run the tests", "kind": "running"},
    )
    assert row([routed])["now"]["text"] == "csv is on step 2 of 3: Run the tests"
    halted = fact(
        title="csv", route={"n": 2, "total": 3, "step": "Push", "kind": "halted"}
    )
    assert row([halted])["now"] == {
        "kind": "stuck",
        "text": "csv stopped at step 2 of 3: Push",
        "moving": "",
    }
    asks = dict(CARD, title="csv", text="Which branch should I use?")
    assert row([fact(card={"id": "c1"})], cards=[asks])["now"] == {
        "kind": "waiting",
        "text": "csv asks: Which branch should I use?",
        "moving": "",
    }
    built = row([fact(unshipped=True, verified=True)])
    assert built["now"] == {"kind": "waiting", "text": built["status"], "moving": ""}


def test_the_persons_move_is_said_by_the_cards_kind_and_what_moves_beside_it():
    """The judge: "asks:" in front of finished work read wrong. Finished
    work says finished and to look it over, a failure says what failed,
    only a question asks; with more than one, the count comes first; what
    moves meanwhile is said too."""
    look = dict(CARD, kind="review", title="notes", text="Drafted the 1.4.0 notes.")
    failed = dict(CARD, kind="failed_stop", title="ci", text="Run the tests failed")
    working = fact(working=True, title="docs", task="Build the search index")
    one = row([fact(card={"id": "c1"})], cards=[look])["now"]
    assert one["text"] == "notes finished: drafted the 1.4.0 notes. Look it over"
    two = row([fact(card={"id": "c1"}), working], cards=[failed, look])["now"]
    assert two == {
        "kind": "waiting",
        "text": "2 things need you; first: ci: Run the tests failed",
        "moving": "docs is working: Build the search index",
    }
    assert "asks" not in one["text"] + two["text"]


def test_since_you_last_looked_lists_what_finished_after_the_mark():
    merged = fact(title="csv", merged_at=NOW - 3600, pr={"url": "https://x/pull/4"})
    checked = fact(title="pdf", verified=True, verified_at=NOW - 7200, unshipped=True)
    never = row([merged, checked])["since"]
    assert (
        never["text"] == "2 things finished so far: csv merged, pdf built and checked"
    )
    assert never["count"] == 0 and "::" not in never["text"]
    assert [i["text"] for i in never["items"]] == [
        "csv merged",
        "pdf built and checked",
    ]
    assert never["items"][0]["link"] == "https://x/pull/4"
    r = R.row(
        "p-0123456789",
        "acme",
        [merged, checked],
        [],
        [],
        NOW,
        NOW,
        kept=True,
        looked_at=NOW - 5000,
    )
    assert r["since"]["text"] == "Since you last looked, csv merged"
    assert r["since"]["count"] == 1
    later = R.row(
        "p-0123456789",
        "acme",
        [merged],
        [],
        [],
        NOW,
        NOW,
        kept=True,
        looked_at=NOW - 60,
    )
    assert later["since"]["text"] == "Nothing new since you last looked"
    extra = [
        {"text": "csv built and checked", "session": "csv", "at": NOW - 30, "link": ""}
    ]
    more = R.row(
        "p-0123456789",
        "acme",
        [merged],
        [],
        [],
        NOW,
        NOW,
        kept=True,
        looked_at=NOW - 5000,
        delivered=extra,
    )
    # a count and the two newest, no time (the header has the last change)
    assert more["since"]["text"] == (
        "Since you last looked, 2 things finished: csv built and checked, csv merged"
    )


def test_go_to_it_opens_the_session_that_is_the_current_work():
    a = fact(title="a", lineage_id="la", touched_at=NOW - 10)
    b = fact(title="b", lineage_id="lb", touched_at=NOW - 50, working=True)
    assert R.go_to([a, b], []) == {"lineage_id": "lb", "title": "b"}
    asks = dict(CARD, title="a")
    assert R.go_to([a, b], [asks]) == {"lineage_id": "la", "title": "a"}
    assert R.go_to([a], []) == {"lineage_id": "la", "title": "a"}
    assert R.go_to([], []) is None
    done = fact(title="a", merged_at=NOW - 60)
    assert [h["text"] for h in R.history([done], NOW)] == ["a merged"]
