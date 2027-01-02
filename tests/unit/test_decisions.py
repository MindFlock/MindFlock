"""Decision cards (``backend.web.core.decisions`` + ``routes/decisions.py``).

The cards are built on the outbox's ``waiting`` list (the one "needs you"
list), so the fixtures below go through ``outbox.build`` and its row helpers
wherever the outbox is the source.
"""

from __future__ import annotations

import re

import pytest
from fastapi import Request

from backend.web.core import decisions as D
from backend.web.core import outbox

NOW = 500_000.0
AGE = re.compile(r"^(just now|\d+ min ago|\d+ h ago|1 day ago|\d+ days ago)$")
PRODUCTS = ("claude", "codex", "gemini", "aider", "cursor", "copilot")
VERBS = ("asked", "finished", "stopped", "failed")


def _row(title, **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
        "diff_stat": {"files": 2, "additions": 48, "deletions": 3},
    }
    base.update(kw)
    return base


DIALOG = {
    "kind": "dialog",
    "id": "d1",
    "parsed": True,
    "question": "Do you want to run this command?",
    "command": "npm test -- --watch=false",
    "options": [
        {"key": "1", "label": "Yes", "kind": "yes"},
        {"key": "2", "label": "Yes, and don't ask again", "kind": "always"},
        {"key": "3", "label": "No", "kind": "no"},
    ],
}


def _halted_flight(session="docs-refresh"):
    return {
        "id": "f1",
        "session": session,
        "state": "halted",
        "plan_name": "Fix and ship",
        "cursor": 1,
        "reason": "the tests failed",
        "updated": NOW - 900,
        "steps": [
            {"id": "s1", "kind": "agent", "title": "Do the work", "config": {}},
            {"id": "s2", "kind": "check", "title": "Run the tests", "config": {}},
            {"id": "s3", "kind": "ship", "title": "Push", "config": {"lane": "push"}},
        ],
        "step_states": {
            "s1": {"state": "done", "note": "", "since": NOW - 1200, "detail": {}},
            "s2": {
                "state": "failed",
                "note": "2 of 43 failed",
                "since": NOW - 900,
                "detail": {
                    "failed_reason": "The tests failed: 2 of 43, both in the date picker"
                },
            },
            "s3": {"state": "pending", "note": "", "since": 0, "detail": {}},
        },
    }


def _review(session="csv-export", **kw):
    base = {
        "id": "c_csv",
        "session": session,
        "title": "Add CSV export",
        "branch": "feat/csv-export",
        "base": "main",
        "diff": {"files": 2, "added": 71, "removed": 4},
        "finished_at": NOW - 360,
        "summary": "Invoices can now be downloaded as a CSV file from the Invoices page.",
        "claims": [
            {
                "text": "Its tests pass",
                "evidence": {"result": "pass", "how": "14 passed"},
            },
            {"text": "Amounts keep two decimals", "evidence": {"result": "none"}},
        ],
        "steps": [
            {
                "text": "Open Invoices → Export CSV.",
                "expect": "Amounts keep two decimals",
            }
        ],
        "verdict": {"state": "open"},
        "closed": None,
        "live": True,
    }
    base.update(kw)
    return base


def _seven():
    """One card of every main kind (the needs-you-7 scenario's shape)."""
    rows = [
        _row(
            "api-auth",
            activity="clarify",
            asking={
                "kind": "dialog",
                "ts": NOW - 120,
                "seq": 4,
                "dialog": DIALOG,
                "dialog_id": "d1",
                "parsed": True,
            },
        ),
        _row(
            "search-index",
            asking={
                "kind": "question",
                "ts": NOW - 600,
                "text": "Should the index skip archived projects too?",
            },
        ),
        _row("csv-export"),
        _row("docs-refresh"),
        _row("billing-export", activity="offline", activity_since=NOW - 3000),
    ]
    todo = outbox._todo_row(
        {
            "id": "t9",
            "text": "Publish 2.4 to customers",
            "why": "approval",
            "what": "publish 2.4",
            "since": NOW - 7200,
        }
    )
    unattended = outbox._unattended_row(
        {
            "key": "u1",
            "state": "open",
            "kind": "template",
            "name": "Nightly docs sweep",
            "at": NOW - 4000,
            "reason": {
                "code": "refused",
                "text": "The nightly docs sweep did not start: the folder is gone",
                "fix": "Pick its folder again in Schedule",
                "at": NOW - 4000,
            },
            "action": {"kind": "run_template", "template": "docs"},
        }
    )
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
        "waiting"
    ]
    waiting += [todo, unattended]
    return D.build(
        rows,
        waiting,
        now=NOW,
        flights=[_halted_flight()],
        reviews=[_review()],
    )


def test_the_seven_kinds_make_seven_cards_with_real_headlines():
    cards = _seven()
    kinds = [c["kind"] for c in cards]
    assert len(cards) == 7, kinds
    assert set(kinds) == {
        "permission",
        "question",
        "review",
        "failed_stop",
        "scheduled_failure",
        "agent_closed",
        "approval",
    }
    for c in cards:
        h = c["headline"]
        assert h and h.lower() not in ("ready to check", "needs you", "waiting")
        assert "ready to check" not in h.lower()
        assert len(h.split()) >= 3, h
    by = {c["kind"]: c for c in cards}
    assert by["review"]["headline"].startswith("Invoices can now be downloaded")
    assert (
        by["permission"]["headline"]
        == "Wants to run a command: npm test -- --watch=false"
    )
    assert by["question"]["headline"] == "Should the index skip archived projects too?"
    assert by["failed_stop"]["headline"].startswith(
        "“Run the tests” failed: The tests failed: 2 of 43"
    )
    assert by["scheduled_failure"]["headline"].startswith(
        "The nightly docs sweep did not start"
    )


def test_bands_come_in_the_list_order_oldest_first_inside():
    cards = _seven()
    bands = [c["band"] for c in cards]
    order = [D.BANDS.index(b) for b in bands]
    assert order == sorted(order)
    assert {c["kind"]: c["band"] for c in cards} == {
        "permission": "blocked",
        "question": "blocked",
        "failed_stop": "trouble",
        "scheduled_failure": "trouble",
        "agent_closed": "trouble",
        "review": "to_check",
        "approval": "yours",
    }
    blocked = [c for c in cards if c["band"] == "blocked"]
    assert [c["kind"] for c in blocked] == ["question", "permission"]  # older first
    assert D.summary(cards) == {
        "count": 7,
        "counts": {"blocked": 2, "trouble": 3, "to_check": 1, "yours": 1},
        "groups": [
            {
                "id": "waiting",
                "band": "blocked",
                "heading": "Waiting on you",
                "short": "waiting",
                "count": 2,
            },
            {
                "id": "stopped",
                "band": "trouble",
                "heading": "Stopped or failing",
                "short": "stopped",
                "count": 3,
            },
            {
                "id": "check",
                "band": "to_check",
                "heading": "To check",
                "short": "to check",
                "count": 1,
            },
            {
                "id": "yours",
                "band": "yours",
                "heading": "From your list",
                "short": "from your list",
                "count": 1,
            },
        ],
        "head": "Needs you 7 · 2 waiting · 3 stopped · 1 to check · 1 from your list",
        "parts": "2 waiting · 3 stopped · 1 to check · 1 from your list",
    }


def test_the_head_names_no_product_and_no_verb():
    for c in _seven():
        assert AGE.match(c["age_text"]), c["age_text"]
        low = c["age_text"].lower()
        assert not any(p in low for p in PRODUCTS + VERBS)
        s = c["session"]
        if s is not None:
            assert set(s) >= {"title", "lineage_id", "agent", "agent_logo", "device"}
            assert s["agent"] == "claude"


def test_each_session_carries_its_agents_logo(monkeypatch, tmp_path):
    (tmp_path / "claude.svg").write_text("<svg/>")
    monkeypatch.setattr(D, "_LOGO_DIRS", (tmp_path,))
    monkeypatch.setattr(D, "_LOGO_CACHE", {})
    cards = _seven()
    with_session = [c for c in cards if c["session"]]
    assert with_session
    assert all(c["session"]["agent_logo"] == "/agents/claude.svg" for c in with_session)
    # No file: the client draws the monogram.
    monkeypatch.setattr(D, "_LOGO_CACHE", {})
    assert D.agent_logo("some-custom-cli") is None


def test_yes_on_a_review_with_nothing_to_ship_says_so():
    (card,) = D.build([_row("csv-export")], [], now=NOW, reviews=[_review()])
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["effect"] == "Marks it reviewed — nothing ships"
    assert card["yes"]["outward"] is False
    # …and the op is exactly the verdict that only marks it reviewed.
    (call,) = card["_acts"]["yes"]
    assert call["path"] == "/api/todo/review/c_csv/verdict"
    assert call["json"] == {"verdict": "looks_good"}
    assert card["no"] == {
        "label": "Not quite…",
        "effect": "You say why and the agent fixes it",
        "op": "no",
        "note_required": True,
    }
    assert card["review"]["far"] == "" and len(card["review"]["far_options"]) == 5


def test_yes_on_a_review_carries_it_as_far_as_its_fast_track():
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    (card,) = D.build(
        [_row("csv-export")], [], now=NOW, reviews=[_review()], autopilot=ap
    )
    assert card["yes"]["label"] == "Looks great: commit, push, open PR"
    assert card["yes"]["effect"] == "Commits, pushes and opens a PR into main"
    assert card["yes"]["outward"] is True and card["yes"]["careful"] is False


def test_a_landed_session_gets_no_check_card_and_is_never_offered_to_ship_again():
    """Judge 7 newcomer 5: theme-toggle's pane said "Landed: PR #312 merged"
    while its Needs you card offered "Looks great: commit, push, open PR".
    Merged work is past review (wave 1.28): from the moment its row says
    merged, the list hands its check card to no screen (the phone's strip
    said "3 finished" over a list of 2 until the slow scan closed it)."""
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    row = _row(
        "csv-export",
        pr_merged=True,
        pr_url="https://github.com/acme/api/pull/312",
    )
    assert D.build([row], [], now=NOW, reviews=[_review()], autopilot=ap) == []
    # Its work's own fact decides merged, when the row has work.
    work = dict(
        row, pr_merged=False, work={"id": "w1", "stage": "deploy", "merged": True}
    )
    assert D.build([work], [], now=NOW, reviews=[_review()], autopilot=ap) == []
    ready = dict(
        row, pr_merged=False, work={"id": "w1", "stage": "you", "merged": False}
    )
    assert [c["kind"] for c in D.build([ready], [], now=NOW, reviews=[_review()])] == [
        "review"
    ]
    # A card whose session is gone is not this rule's business.
    assert [c["kind"] for c in D.build([], [], now=NOW, reviews=[_review()])] == [
        "review"
    ]


def test_a_press_on_a_card_that_landed_meanwhile_only_marks_it_reviewed():
    """A screen that still shows the card (opened before the merge) gets the
    landed words for its Yes: nothing left to commit, push or open."""
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    row = _row(
        "csv-export",
        pr_merged=True,
        pr_url="https://github.com/acme/api/pull/312",
    )
    ctx = D._Ctx({"csv-export": row}, {}, ap, None, NOW)
    card = D._review_card(ctx, _review())
    assert card["headline"].startswith("Already landed: PR #312 merged. ")
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["effect"] == "Marks it reviewed — it already landed"
    assert card["yes"]["outward"] is False
    assert "commit" not in card["yes"]["label"] and "push" not in card["yes"]["effect"]
    assert card["review"]["far"] == ""
    assert card["review"]["far_source"] == "landed"
    assert card["review"]["far_rule"] == "PR #312 merged"
    # Nothing to pick: no end can ship work that already landed.
    assert card["review"]["far_options"] == []


def test_a_change_after_the_merge_is_offered_again():
    """``pr_merged`` is cleared by any commit or change after the merge
    (core.agent_state): the card then offers to carry the new work."""
    ap = {"csv-export": {"depth": "pr", "base": "main"}}
    row = _row(
        "csv-export",
        pr_merged=False,
        pr_url="https://github.com/acme/api/pull/312",
    )
    (card,) = D.build([row], [], now=NOW, reviews=[_review()], autopilot=ap)
    assert card["yes"]["label"] == "Looks great: commit, push, open PR"
    assert not card["headline"].startswith("Already landed")
    assert len(card["review"]["far_options"]) == 5


def test_landed_words_name_the_pr_or_say_it_plainly():
    assert D.landed_words({"pr_url": "https://github.com/a/b/pull/7"}) == "PR #7 merged"
    assert D.landed_words({}) == "its pull request is merged"


def test_a_failed_check_turns_yes_into_do_it_anyway():
    rv = _review(
        claims=[{"text": "Amounts keep two decimals", "evidence": {"result": "fail"}}]
    )
    ap = {"csv-export": {"depth": "push"}}
    (card,) = D.build([_row("csv-export")], [], now=NOW, reviews=[rv], autopilot=ap)
    assert card["yes"]["label"] == "Do it anyway: commit, push"
    assert card["yes"]["careful"] is True
    assert card["look_at"]["text"].startswith("Amounts keep two decimals")
    did = next(f for f in card["folds"] if f["id"] == "did")
    assert did["counts"] == "0✓ 1✗"


@pytest.mark.parametrize(
    "words,review,permission,failed",
    [
        (
            "plain",
            "Looks good",
            ("Allow once", "Don't allow…"),
            ("Let the agent fix it", "Stop the route…"),
        ),
        (
            "friendly",
            "Looks great",
            ("Sure, just this once", "No thanks…"),
            ("Please fix it", "Stop here…"),
        ),
        (
            "casual",
            "Nice",
            ("Sure, once", "Nah…"),
            ("Intern, please fix", "Stop, I'll look…"),
        ),
    ],
)
def test_the_three_word_sets_change_labels_never_effects(
    words, review, permission, failed
):
    rows = [
        _row(
            "api-auth",
            activity="clarify",
            asking={"kind": "dialog", "ts": NOW - 5, "seq": 1, "dialog": DIALOG},
        ),
        _row("csv-export"),
        _row("docs-refresh"),
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    cards = D.build(
        rows,
        waiting,
        now=NOW,
        words=words,
        reviews=[_review()],
        flights=[_halted_flight()],
    )
    by = {c["kind"]: c for c in cards}
    assert by["review"]["yes"]["label"] == review + ": mark it reviewed"
    assert (
        by["permission"]["yes"]["label"],
        by["permission"]["no"]["label"],
    ) == permission
    assert (
        by["failed_stop"]["yes"]["label"],
        by["failed_stop"]["no"]["label"],
    ) == failed
    assert by["permission"]["yes"]["effect"] == "Runs this one command"
    assert (
        by["failed_stop"]["yes"]["effect"]
        == "The agent fixes it, then “Run the tests” runs again"
    )
    assert by["review"]["yes"]["effect"] == "Marks it reviewed — nothing ships"


def test_a_no_that_opens_the_note_form_ends_in_an_ellipsis_in_every_set():
    for kind, sets in D.BUTTON_WORDS.items():
        for name, (_yes, no) in sets.items():
            if kind == "scheduled_failure":
                assert not no.endswith("…")
            else:
                assert no.endswith("…"), (kind, name, no)


def test_a_permission_card_presses_the_prompts_own_keys_pinned_to_its_ask():
    rows = [
        _row(
            "api-auth",
            activity="clarify",
            asking={
                "kind": "dialog",
                "ts": NOW - 5,
                "seq": 7,
                "dialog": DIALOG,
                "dialog_id": "d1",
            },
        )
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    (card,) = D.build(rows, waiting, now=NOW)
    (yes,) = card["_acts"]["yes"]
    assert yes["path"] == "/api/instances/api-auth/answer"
    assert yes["json"] == {"by": "user", "dialog_id": "d1", "seq": 7, "keys": ["1"]}
    press_no, tell = card["_acts"]["no"]
    assert press_no["json"]["keys"] == ["3"]
    assert tell["path"] == "/api/instances/api-auth/revive-send" and tell["if_note"]
    assert D.fill_note(tell, "use the CI script")["json"] == {
        "text": "use the CI script"
    }
    assert {
        "label": "Allow always",
        "op": "allow_always",
        "effect": "It won't ask for this again. Answers “2. Yes, and don't ask again”",
    } in card["extras"]
    assert card["look_at"] == {"text": "npm test -- --watch=false", "kind": "command"}


def _permission_card(dialog):
    rows = [
        _row(
            "api-auth",
            activity="clarify",
            asking={
                "kind": "dialog",
                "ts": NOW - 5,
                "dialog": dialog,
                "dialog_id": "d1",
            },
        )
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    (card,) = D.build(rows, waiting, now=NOW)
    return card


def test_a_look_at_line_says_what_it_is_a_command_a_file_or_nothing():
    """Judge 3 read "Look at:" as an order with no object: a command is
    labelled "It wants to run:", a file "The file:", anything else nothing
    (the web's lib/cardFace lookLabel, the phone's mobile-stack lookLabel)."""
    edit = dict(
        DIALOG,
        heading="Edit file",
        command=None,
        detail="services/search/limits.py",
        question="Do you want to make this edit to limits.py?",
    )
    assert _permission_card(edit)["look_at"] == {
        "text": "services/search/limits.py",
        "kind": "file",
    }
    trust = dict(
        DIALOG, heading="Accessing workspace:", command=None, detail="/Users/me/app"
    )
    assert _permission_card(trust)["look_at"] == {"text": DIALOG["question"]}
    assert D.LOOK_LABELS == {"command": "It wants to run:", "file": "The file:"}
    assert D.dialog_file({"heading": "Create file", "detail": "a.txt"}) == "a.txt"
    assert D.dialog_file({"heading": "Edit file", "command": "x", "detail": "a"}) == ""


def test_a_halt_point_says_who_put_it_there_and_its_short_says_where():
    from backend.web.core import needs_you

    card = {
        "kind": "paused",
        "headline": "Paused before “Push”: you asked it to stop there",
    }
    assert needs_you.short_of(card) == "Paused before “Push”"


def test_a_claim_with_no_proof_says_so_plainly():
    assert D.NO_PROOF == "the agent says so; not checked"


def test_the_id_is_stable_for_the_ask_and_new_for_the_next_one():
    def card(seq):
        rows = [
            _row(
                "api-auth",
                activity="clarify",
                asking={"kind": "dialog", "ts": NOW - 5, "seq": seq, "dialog": DIALOG},
            )
        ]
        waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"][
            "waiting"
        ]
        return D.build(rows, waiting, now=NOW)[0]["id"]

    assert card(3) == card(3)
    assert card(3) != card(4)
    assert re.match(r"^permission-[0-9a-f]{12}$", card(3))


def test_one_card_per_session_its_most_urgent():
    rows = [
        _row(
            "csv-export",
            activity="clarify",
            asking={"kind": "dialog", "ts": NOW - 5, "seq": 1, "dialog": DIALOG},
        )
    ]
    waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    cards = D.build(rows, waiting, now=NOW, reviews=[_review()])
    assert [c["kind"] for c in cards] == ["permission"]


def test_the_session_filter_and_a_dismissal():
    cards = _seven()
    only = D.build(
        [_row("csv-export")], [], now=NOW, reviews=[_review()], session="csv-export"
    )
    assert [c["kind"] for c in only] == ["review"]
    closed = next(c for c in cards if c["kind"] == "agent_closed")
    assert closed["_acts"]["no"] == [
        {"method": "LOCAL", "path": "dismiss", "json": {}, "if_note": False}
    ]
    rows = [_row("billing-export", activity="offline", activity_since=NOW - 3000)]
    assert len(D.build(rows, [], now=NOW)) == 1
    assert D.build(rows, [], now=NOW, dismissed=[closed["id"]]) == []


def test_a_paused_route_before_push_is_an_outward_yes():
    fl = _halted_flight()
    fl.update(state="paused", reason="halt point", cursor=2)
    (card,) = D.build([_row("docs-refresh")], [], now=NOW, flights=[fl])
    assert card["kind"] == "paused" and card["band"] == "blocked"
    assert card["yes"]["label"] == "Carry on"
    assert card["yes"]["effect"] == "Commits and pushes it to origin"
    assert card["yes"]["outward"] is True
    assert card["no"]["note_required"] is True
    # Push is the last stop: skipping it finishes the route, so nothing is
    # resumed after it (a Carry on there was refused: judge 10 daily 2).
    assert [c["path"] for c in card["_acts"]["skip"]] == [
        "/api/flights/f1/steps/s3/skip",
    ]
    assert card["_said"]["skip"] == "Skipped Push; the route finished"


def _search_index_flight():
    """The route GET /api/flights served for search-index in the v1-fleet
    scratch app: paused before its last stop, Push, a halt point."""
    return {
        "id": "f_7d4feb",
        "session": "search-index",
        "plan_name": "Reindex and push",
        "state": "paused",
        "reason": "halt point",
        "cursor": 1,
        "updated": NOW - 60,
        "steps": [
            {"id": "s1", "kind": "command", "title": "Rebuild the index"},
            {
                "id": "s2",
                "kind": "ship",
                "title": "Push",
                "halt": True,
                "config": {"lane": "push"},
            },
        ],
        "step_states": {
            "s1": {"state": "done", "since": NOW - 70, "note": "exit 0", "detail": {}},
            "s2": {
                "state": "pending",
                "since": 0.0,
                "note": "",
                "detail": {"halt_hit": True},
            },
        },
    }


def test_skipping_the_last_stop_with_no_remote_is_one_call_and_says_it_finished(
    tmp_path,
):
    import subprocess

    from backend.web.core import flights as F

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    row = _row("search-index", repo="acme-api", path=str(tmp_path))
    (card,) = D.build([row], [], now=NOW, flights=[_search_index_flight()])
    assert card["kind"] == "paused" and card["yes"]["label"] == "Skip this stop"
    assert card["_acts"]["yes"] == card["_acts"]["skip"]
    assert [c["path"] for c in card["_acts"]["yes"]] == [
        "/api/flights/f_7d4feb/steps/s2/skip"
    ]
    assert "Skips it; the route finishes" in card["yes"]["effect"]
    assert "carries on" not in card["yes"]["effect"]
    assert card["_said"] == {
        "skip": "Skipped Push; the route finished",
        "yes": "Skipped Push; the route finished",
    }
    # Why no resume may follow: the real skip finishes this route, and a
    # Carry on on a finished route is refused.
    after = F.op_skip(dict(_search_index_flight(), history=[]), "s2", now=NOW)
    assert after["state"] in F.FINAL
    with pytest.raises(F.FlightError):
        F._not_final(after)


def test_a_skip_carries_on_only_into_a_stop_that_is_no_halt_point():
    fl = _search_index_flight()
    fl["steps"].append({"id": "s3", "kind": "command", "title": "Tell the team"})
    fl["step_states"]["s3"] = {"state": "pending", "since": 0.0, "detail": {}}
    (card,) = D.build([_row("search-index")], [], now=NOW, flights=[fl])
    assert [c["path"] for c in card["_acts"]["skip"]] == [
        "/api/flights/f_7d4feb/steps/s2/skip",
        "/api/flights/f_7d4feb/resume",
    ]
    assert card["_said"]["skip"] == "Skipped Push; on to Tell the team"
    fl["steps"][2]["halt"] = True
    (card,) = D.build([_row("search-index")], [], now=NOW, flights=[fl])
    assert [c["path"] for c in card["_acts"]["skip"]] == [
        "/api/flights/f_7d4feb/steps/s2/skip"
    ]
    assert card["_said"]["skip"] == "Skipped Push; paused before Tell the team"


def test_a_scheduled_failure_is_mindflocks_own_question_no_note():
    card = next(c for c in _seven() if c["kind"] == "scheduled_failure")
    assert card["yes"] == {
        "label": "Try again",
        "effect": "Starts it now in a new session",
        "op": "yes",
        "outward": False,
        "careful": False,
    }
    assert (
        card["no"]["note_required"] is False and card["no"]["effect"] == "Off the list"
    )
    assert card["_acts"]["yes"][0]["path"] == "/api/unattended/u1/run"
    assert card["session"] is None and card["subject"] == "“Nightly docs sweep”"


def test_an_approval_is_outward_and_careful():
    card = next(c for c in _seven() if c["kind"] == "approval")
    assert card["yes"]["label"] == "Approve: publish 2.4"
    assert card["yes"]["outward"] is True and card["yes"]["careful"] is True
    assert card["band"] == "yours"


def test_a_ship_you_asked_to_see_first():
    rows = [_row("csv-export")]
    ap = {
        "csv-export": {
            "state": "awaiting",
            "depth": "agent",
            "lane": "pr",
            "ask_first": True,
            "updated": NOW - 30,
            "started": NOW - 600,
            "base": "main",
        }
    }
    waiting = [
        {
            "key": "k",
            "title": "csv-export",
            "kind": "approve",
            "step": "push",
            "lane": "pr",
            "since": NOW - 30,
            "armed_at": NOW - 600,
            "preview": {
                "commit_message": "Add CSV export\n\nbody",
                "files": 2,
                "add": 71,
                "del": 4,
            },
        }
    ]
    (card,) = D.build(rows, waiting, now=NOW, autopilot=ap)
    assert card["kind"] == "ship" and card["yes"]["label"] == "Open the PR"
    assert card["yes"]["effect"] == "Commits, pushes and opens a PR into main"
    assert card["yes"]["outward"] is True
    assert card["_acts"]["yes"][0]["json"] == {"lane": "pr"}
    assert card["headline"] == "Ready to open a PR: Add CSV export"


def test_acts_only_answers_the_cards_own_ops():
    card = next(c for c in _seven() if c["kind"] == "review")
    assert D.acts(card, "yes")
    assert D.acts(card, "agent_check")
    assert D.acts(card, "pick_1") is None
    assert "_acts" not in D.public(card)


def test_age_text():
    assert D.age_text(NOW - 10, NOW) == "just now"
    assert D.age_text(NOW - 360, NOW) == "6 min ago"
    assert D.age_text(NOW - 7300, NOW) == "2 h ago"
    assert D.age_text(NOW - 90000, NOW) == "1 day ago"
    assert D.age_text(NOW - 3 * 86400, NOW) == "3 days ago"
    assert D.age_text(0, NOW) == ""


# --------------------------------------------------------------------------- #
# "decisions changed"
# --------------------------------------------------------------------------- #
def test_recheck_emits_only_when_the_list_changed(monkeypatch):
    from backend.web.core import events

    heard = []
    unsub = events.BUS.subscribe(
        lambda e: heard.append(e) if e["event"] == D.EVENT else None
    )
    try:
        state = {"cards": _seven()}
        monkeypatch.setattr(D, "decisions", lambda session="": state["cards"])
        monkeypatch.setitem(D._WATCH, "last", None)
        assert D.recheck()["count"] == 7
        assert D.recheck() is None  # same list: quiet
        state["cards"] = state["cards"][1:]
        data = D.recheck()
        assert data["count"] == 6 and len(data["ids"]) == 6
        assert [e["data"]["count"] for e in heard] == [7, 6]
    finally:
        unsub()
        monkeypatch.setitem(D._WATCH, "last", None)


def test_the_watch_ignores_its_own_event(monkeypatch):
    poked = []
    monkeypatch.setattr(D, "poke", lambda: poked.append(1))
    D._on_event({"event": D.EVENT})
    D._on_event({"event": "session.activity_changed"})
    assert poked == [1]


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


@pytest.fixture
def seven(monkeypatch):
    cards = _seven()
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    return cards


@pytest.fixture
def calls(monkeypatch):
    from backend.web.routes import decisions as R

    seen = []

    async def fake(request, method, path, body):
        seen.append((method, path, body))
        return seen_status.get(path, 200), {"ok": True}

    seen_status = {}
    monkeypatch.setattr(R, "_call", fake)
    return seen, seen_status


def test_get_lists_every_card_without_the_plan(client, seven):
    r = client.get("/api/decisions")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 7 and len(body["cards"]) == 7
    assert body["counts"] == {"blocked": 2, "trouble": 3, "to_check": 1, "yours": 1}
    assert body["words"] == "friendly"
    assert all("_acts" not in c for c in body["cards"])
    one = client.get("/api/decisions", params={"session": "csv-export"}).json()
    assert [c["kind"] for c in one["cards"]] == ["review"]
    assert one["count"] == 7  # the one count is the whole list


def test_post_yes_runs_the_cards_own_endpoint(client, seven, calls):
    seen, _ = calls
    review = next(c for c in seven if c["kind"] == "review")
    r = client.post("/api/decisions/%s/yes" % review["id"], json={})
    assert r.status_code == 200, r.text
    assert r.json()["effect"] == "Marks it reviewed — nothing ships"
    assert seen == [
        ("POST", "/api/todo/review/c_csv/verdict", {"verdict": "looks_good"})
    ]


def test_a_skip_that_finishes_the_route_says_so_and_sends_nothing_more(
    client, monkeypatch, calls, tmp_path
):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    row = _row("search-index", repo="acme-api", path=str(tmp_path))
    cards = D.build([row], [], now=NOW, flights=[_search_index_flight()])
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    monkeypatch.setattr(D, "poke", lambda: None)
    seen, status = calls
    # Any resume after the skip is refused the way the real route refuses it.
    status["/api/flights/f_7d4feb/resume"] = 409
    r = client.post("/api/decisions/%s/yes" % cards[0]["id"], json={})
    assert r.status_code == 200, r.text
    assert [p for _, p, _ in seen] == ["/api/flights/f_7d4feb/steps/s2/skip"]
    assert r.json()["said"] == "Skipped Push; the route finished"


def test_a_steps_own_said_is_passed_on_and_written_down(client, seven, monkeypatch):
    """Open work's actions answer with what they did, with the work's name
    ("Set aside: rate-limits"): the route passes it on, so the phone and
    the web print it after the answer, and Your answers keeps it."""
    from backend.web.routes import decisions as R

    async def said(request, method, path, body):
        return 200, {"ok": True, "said": "  Set aside: rate-limits  "}

    monkeypatch.setattr(R, "_call", said)
    kept = []
    monkeypatch.setattr(
        R._needs_you, "record_card", lambda card, op, **kw: kept.append(kw)
    )
    review = next(c for c in seven if c["kind"] == "review")
    r = client.post("/api/decisions/%s/yes" % review["id"], json={})
    assert r.status_code == 200, r.text
    assert r.json()["said"] == "Set aside: rate-limits"
    assert r.json()["effect"] == "Marks it reviewed — nothing ships"
    assert kept[0]["outcome"] == "Set aside: rate-limits"


def test_no_said_from_a_step_or_the_card_sends_none(client, seven, calls):
    review = next(c for c in seven if c["kind"] == "review")
    r = client.post("/api/decisions/%s/yes" % review["id"], json={})
    assert r.status_code == 200, r.text
    assert "said" not in r.json()


def test_an_agent_bound_no_needs_a_note(client, seven, calls):
    seen, _ = calls
    review = next(c for c in seven if c["kind"] == "review")
    r = client.post("/api/decisions/%s/no" % review["id"], json={})
    assert r.status_code == 400 and r.json()["code"] == "note_required"
    assert seen == []
    r = client.post(
        "/api/decisions/%s/no" % review["id"], json={"note": "  The totals are off  "}
    )
    assert r.status_code == 200
    assert seen == [
        (
            "POST",
            "/api/todo/review/c_csv/verdict",
            {"verdict": "send_back", "note": "The totals are off"},
        )
    ]


def test_mindflocks_own_no_needs_no_note(client, seven, calls):
    seen, _ = calls
    card = next(c for c in seven if c["kind"] == "scheduled_failure")
    r = client.post("/api/decisions/%s/no" % card["id"])
    assert r.status_code == 200
    assert seen == [("POST", "/api/unattended/u1/dismiss", {})]


def test_a_gone_card_and_an_unknown_op(client, seven, calls):
    r = client.post("/api/decisions/review-000000000000/yes", json={})
    assert r.status_code == 404 and r.json()["code"] == "gone"
    review = next(c for c in seven if c["kind"] == "review")
    r = client.post("/api/decisions/%s/pick_1" % review["id"], json={})
    assert r.status_code == 400 and r.json()["code"] == "unknown_op"


def test_a_refused_step_passes_its_status_through(client, seven, calls):
    seen, status = calls
    status["/api/flights/f1/steps/s2/op/fix"] = 409
    card = next(c for c in seven if c["kind"] == "failed_stop")
    r = client.post("/api/decisions/%s/yes" % card["id"], json={})
    assert r.status_code == 409
    assert (
        r.json()["step"] == "/api/flights/f1/steps/s2/op/fix"
        and r.json()["ok"] is False
    )


def test_a_prompt_that_moved_on_is_refused_with_a_plain_sentence(
    client, seven, monkeypatch
):
    """The row a poll behind the screen: the card's press reaches /answer,
    which refuses it (the prompt on screen is another one). The person reads
    the server's sentence, and `code` says what happened to the CLI and the
    phone: nothing was typed into the new prompt."""
    from backend.web.core import agent_io
    from backend.web.routes import decisions as R

    async def moved_on(request, method, path, body):
        return 409, {"error": agent_io.PROMPT_CHANGED_TEXT, "dialog_changed": True}

    monkeypatch.setattr(R, "_call", moved_on)
    card = next(c for c in seven if c["kind"] == "failed_stop")
    r = client.post("/api/decisions/%s/yes" % card["id"], json={})
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "changed" and body["ok"] is False
    assert body["error"].startswith("The prompt changed before this answer arrived")
    assert "nothing was typed" in body["error"]


def test_open_does_nothing_on_the_server(client, seven, calls):
    seen, _ = calls
    card = next(c for c in seven if c["kind"] == "permission")
    r = client.post("/api/decisions/%s/open" % card["id"], json={})
    assert r.json() == {"ok": True, "id": card["id"], "op": "open", "open": "api-auth"}
    assert seen == []


def test_leave_it_closed_takes_the_card_off_the_list(client, seven, calls, monkeypatch):
    left = []
    monkeypatch.setattr(D, "dismiss", lambda cid, now=None: left.append(cid))
    card = next(c for c in seven if c["kind"] == "agent_closed")
    r = client.post("/api/decisions/%s/no" % card["id"], json={})
    assert r.status_code == 200 and left == [card["id"]]


def test_the_in_process_call_reaches_the_real_route_with_the_callers_headers(
    client, monkeypatch
):
    """``_call`` posts through the app itself: here, into this very route,
    which answers 404 for a card that is not on the (empty) list."""
    monkeypatch.setattr(D, "decisions", lambda session="": [])
    from backend.web.routes import decisions as R

    captured = {}

    @R.router.get("/api/decisions-test-echo")
    async def _echo(request: Request):  # pragma: no cover - test-only route
        captured["auth"] = request.headers.get("authorization")
        return R.JSONResponse({"n": 1})

    from backend.web import server

    server.app.router.routes.insert(0, R.router.routes[-1])
    try:

        class _Req:
            scope = {
                "headers": [
                    (b"authorization", b"Bearer t0k"),
                    (b"host", b"testserver"),
                ],
                "scheme": "http",
                "client": ("127.0.0.1", 5000),
                "server": ("testserver", 80),
            }

        import asyncio

        status, body = asyncio.run(
            R._call(_Req(), "POST", "/api/decisions/x-1/yes", {})
        )
        assert status == 404 and body["code"] == "gone"
        status, body = asyncio.run(
            R._call(_Req(), "GET", "/api/decisions-test-echo", {})
        )
        assert status == 200 and body == {"n": 1} and captured["auth"] == "Bearer t0k"
    finally:
        server.app.router.routes.pop(0)
        R.router.routes.pop()


# --- the checks a route and Verify ran go on the card (judge 6 daily 10) ---


def _route(session="csv-export", states=None, kinds=None):
    kinds = kinds or [
        ("s1", "agent", "Write it"),
        ("s2", "command", "Run the tests"),
        ("s3", "checks", ""),
        ("s4", "verify", "Verify"),
    ]
    states = states or {}
    return {
        "id": "f1",
        "session": session,
        "state": "done",
        "steps": [{"id": i, "kind": k, "title": t} for i, k, t in kinds],
        "step_states": {
            i: states.get(i, {"state": "pending", "note": "", "detail": {}})
            for i, _k, _t in kinds
        },
    }


def test_route_checks_lists_the_stops_that_checked_the_work():
    fl = _route(
        states={
            "s1": {"state": "done", "detail": {"receipt": "wrote it"}},
            "s2": {"state": "done", "note": "exit 0", "detail": {"receipt": "exit 0"}},
            "s3": {"state": "failed", "note": "2 of 9 checks failed", "detail": {}},
            "s4": {"state": "skipped", "detail": {}},
        }
    )
    assert D.route_checks(fl) == [
        {"name": "Run the tests", "detail": "exit 0", "passed": True},
        {"name": "CI checks", "detail": "2 of 9 checks failed", "passed": False},
    ]
    running = _route(states={"s2": {"state": "running", "detail": {}}})
    assert D.route_checks(running) == [
        {
            "name": "Run the tests",
            "detail": "still running",
            "passed": None,
            "running": True,
        }
    ]
    assert D.route_checks(None) == [] and D.route_checks({}) == []


def test_a_review_card_shows_its_routes_tests_not_only_the_claims():
    fl = _route(
        states={"s2": {"state": "done", "detail": {"receipt": "41 passed"}}},
    )
    (card,) = D.build(
        [_row("csv-export")],
        [],
        now=NOW,
        reviews=[_review()],
        routes={"csv-export": fl},
    )
    checks = card["review"]["checks"]
    assert checks[0] == {"name": "Run the tests", "detail": "41 passed", "passed": True}
    assert [c["name"] for c in checks[1:]] == [
        "Its tests pass",
        "Amounts keep two decimals",
    ]
    assert card["review"]["checks_head"] == "all 2 passed"


def test_a_failed_route_check_makes_yes_careful_and_says_what_failed():
    fl = _route(
        states={
            "s2": {
                "state": "failed",
                "note": "exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed",
                "detail": {},
            }
        }
    )
    ap = {"csv-export": {"depth": "push"}}
    (card,) = D.build(
        [_row("csv-export")],
        [],
        now=NOW,
        reviews=[_review()],
        autopilot=ap,
        routes={"csv-export": fl},
    )
    assert card["review"]["checks_head"] == "1 of 2 failed"
    assert card["yes"]["careful"] is True
    assert card["yes"]["label"] == "Do it anyway: commit, push"
    assert card["look_at"]["text"] == (
        "Run the tests failed: exited 1: FAIL src/App.test.tsx: 2 failed, 41 passed"
    )


def test_the_sessions_own_verify_is_a_check_once_it_has_an_answer():
    passed = {
        "state": "passed",
        "steps": {"total": 4, "agent_done": 4, "human": 0},
        "failed_steps": [],
    }
    failed = {
        "state": "failed",
        "steps": {"total": 4, "agent_done": 3, "human": 0},
        "failed_steps": [
            {"id": "x", "text": "Export keeps decimals", "note": "1.5 shown as 1.50000"}
        ],
    }
    assert D.verify_check({"verify": passed}) == {
        "name": "Its Verify",
        "detail": "4 of 4 steps checked",
        "passed": True,
    }
    assert D.verify_check({"verify": failed}) == {
        "name": "Its Verify",
        "detail": "Export keeps decimals: 1.5 shown as 1.50000",
        "passed": False,
    }
    assert D.verify_check({"verify": {"state": "verifying"}}) is None
    assert D.verify_check({}) is None
    (card,) = D.build(
        [_row("csv-export", verify=passed)], [], now=NOW, reviews=[_review()]
    )
    assert card["review"]["checks"][0]["name"] == "Its Verify"
    # A route with a Verify stop says it there, not twice.
    fl = _route(states={"s4": {"state": "done", "detail": {"receipt": "verified"}}})
    (card,) = D.build(
        [_row("csv-export", verify=passed)],
        [],
        now=NOW,
        reviews=[_review()],
        routes={"csv-export": fl},
    )
    names = [c["name"] for c in card["review"]["checks"]]
    assert names.count("Verify") == 1 and "Its Verify" not in names


def _stepped(step, seq, *, submit=False, turn="Ask me two things"):
    steps = [
        {"label": "Language"},
        {"label": "Test runner"},
        {"submit": True, "label": "Submit"},
    ]
    q = ["Which language?", "Which test runner?", "Ready to submit your answers?"][step]
    dialog = {
        "kind": "select",
        "id": "q%d" % seq,
        "parsed": True,
        "question": q,
        "step": step,
        "steps": steps,
        "options": [
            {"key": "1", "label": "One", "kind": "pick"},
            {"key": "2", "label": "Two", "kind": "pick"},
        ],
    }
    return _row(
        "ask-two",
        activity="clarify",
        activity_since=NOW - 10 + seq,
        last_prompt_full=turn,
        asking={
            "kind": "dialog",
            "select": True,
            "seq": seq,
            "ts": NOW - 10 + seq,
            "dialog": dialog,
        },
    )


def _ask_card(row, now=NOW):
    waiting = outbox.build([row], [], {}, now=now, today_start=now - 3600)["groups"][
        "waiting"
    ]
    return [c for c in D.build([row], waiting, now=now) if c["kind"] == "choice"][0]


def test_a_question_in_steps_is_one_card_until_it_is_sent():
    """Live run: each step of a two-step question was a new card (its id the
    hash of each step's ask), so Needs you went to the next session's card
    after step 1 and again at the review. One id from what does not change:
    the session, the steps' labels, the prompt's turn — and its place in the
    list stays where step 1 put it."""
    D.reset_steps()
    one = _ask_card(_stepped(0, 1))
    two = _ask_card(_stepped(1, 2))
    review = _ask_card(_stepped(2, 3))
    assert one["id"] == two["id"] == review["id"]
    assert one["since"] == two["since"] == review["since"]
    # Sent (claude moves on): the ask is gone, and the next question with the
    # same labels is a new card.
    idle = _row("ask-two", activity="working")
    D.build([idle], [], now=NOW)
    again = _ask_card(_stepped(0, 4))
    assert again["id"] != one["id"]
    # A new turn with the same labels is a new card too.
    D.reset_steps()
    other = _ask_card(_stepped(0, 5, turn="Ask me again"))
    assert other["id"] != one["id"]


def test_a_question_in_steps_keeps_its_place_ahead_of_two_cards_behind_it():
    """The page, the corner and the phone show the list's order: with two
    cards waiting behind, the question stays first through step 1, step 2
    and the review (live run: at step 2 a newer `since` put it behind them)."""
    D.reset_steps()
    behind = [
        _row(
            "perm-c",
            activity="clarify",
            activity_since=NOW - 8,
            asking={
                "kind": "dialog",
                "seq": 1,
                "ts": NOW - 8,
                "dialog": dict(DIALOG, id="dc"),
            },
        ),
        _row(
            "perm-a",
            activity="clarify",
            activity_since=NOW - 7,
            asking={
                "kind": "dialog",
                "seq": 1,
                "ts": NOW - 7,
                "dialog": dict(DIALOG, id="da", command="ls"),
            },
        ),
    ]
    firsts = []
    for step, seq in ((0, 1), (1, 6), (2, 9)):
        rows = [_stepped(step, seq)] + behind
        waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
            "waiting"
        ]
        cards = D.build(rows, waiting, now=NOW)
        assert [c["session"]["title"] for c in cards][:3] == [
            "ask-two",
            "perm-c",
            "perm-a",
        ], step
        firsts.append(cards[0]["id"])
    assert len(set(firsts)) == 1


def test_a_review_headline_is_never_a_sentence_cut_short():
    """Laptop L7: "Finished: <start of the task>… — does it look right?" came
    from the server already cut. A headline is whole, or the first sentence
    of a long text, or the session's name: never chopped with "…"."""
    from backend.web.addons.todo import review as R

    task = (
        "Move the invoice export to a background job. "
        + "Keep every column the page has today and the totals row, " * 6
    )
    assert R.short_name(task) == "Move the invoice export to a background job."
    one_long = "Move the invoice export to a background job " + "and more " * 30
    assert R.short_name(one_long) == ""
    assert R._headline("csv-export", None, {"task_headline": one_long}) == "csv-export"
    # A long summary: its first sentence, whole.
    long_summary = "Invoices export as CSV. " + "It also keeps the totals row. " * 12
    (card,) = D.build(
        [_row("csv-export")],
        [],
        now=NOW,
        reviews=[_review(summary=long_summary)],
    )
    assert card["headline"] == "Invoices export as CSV."
    # A title stored cut (an older store): the session's name, not the cut.
    (card,) = D.build(
        [_row("csv-export")],
        [],
        now=NOW,
        reviews=[_review(summary="", title="Move the invoice export to a backgr…")],
    )
    assert "…" not in card["headline"]
    assert card["headline"] == "Finished: csv-export — does it look right?"
