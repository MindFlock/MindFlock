"""Dispatch's no-model path measured on a realistic set (tests/unit/
dispatch_corpus.py: 88 messages over the preview fleet, plus 24 held out).

Measured with ``settings={"model": "words"}`` (the model path cannot run
here; its prompt and answer handling are tested with fakes in
test_dispatch.py and below).

Before wave 1.28 (v1-wave-1.23 + 1.27): corpus 96 pieces, 69 right, 0
asked, **27 wrong** (15 duplicate new sessions, 12 vague texts started as
sessions); held out 24 pieces, 16 right, **8 wrong**.
After: corpus 94 pieces, 92 right, 2 asked, **0 wrong**; held out 24 right,
0 wrong (round one counted an allowed ask as right).

Round two counts three numbers per set: right by itself / asked (of those,
with one right place) / wrong.

* the lead's 32, unseen in round one: 14 / 17 / **1** before → 25 / 7 (0) / 0
* corpus: 72 / 22 (1) / 0 (most of its asks are meant: "go ahead")
* held out: 16 / 8 (0) / 0
* fresh 30, written after round two was tuned, scored once: 21 / 5 (1) /
  **4**; fixed → 22 / 8 (1) / 0, and no longer unseen.

A wrong send costs far more than a question, so ``wrong`` is pinned at zero,
``asked_one`` under a ceiling and ``right`` above a line.
"""

from __future__ import annotations

import json

from backend.web.core import prompt_router as pr

from . import dispatch_corpus as dc

import datetime as _dt
import types

import pytest

from backend.web.core import message_kind as _mk


def _bare(place):
    """A choice without its ``why`` (the fact that tells it from the other
    sessions offered: prompt_router ``_ask_three``)."""
    return {k: v for k, v in place.items() if k != "why"}


@pytest.fixture(autouse=True)
def _daytime(monkeypatch):
    """A clock at 10:00: "tonight" read after nine at night asks instead
    (brief w130), so the corpus must not depend on when it runs."""
    at = _dt.datetime(2026, 12, 28, 10, 0).timestamp()
    monkeypatch.setattr(_mk, "time", types.SimpleNamespace(time=lambda: at))


def test_no_message_of_the_corpus_is_sent_to_the_wrong_place():
    got = dc.score(pr)
    c = got["counts"]
    assert c["wrong"] == 0, dc.report(pr)
    assert c["duplicate"] == 0 and c["wrong_session"] == 0
    # Three numbers: right by itself / asked / wrong. Most asks here are
    # meant ("go ahead", "it still doesn't work"); the ones with one right
    # place stay under a ceiling.
    # Shared words alone never send (the lead's w130 decision): more is
    # asked, never more is wrong.
    assert c["right"] >= 57, dc.report(pr)
    # "Make the reset tokens last 15 minutes. Also the getting-started guide
    # …" now stays one held piece: a sentence after another joins it unless
    # it is clearly its own thing (the lead's w130 rule); asked, not wrong.
    assert c["split_wrong"] <= 1, dc.report(pr)
    assert got["messages"] >= 80


def test_the_held_out_set_is_never_sent_wrong():
    got = dc.score_set(pr, dc.HELD_OUT)
    assert got["counts"]["wrong"] == 0, got["misses"]
    assert got["counts"]["right"] >= 14, got["misses"]


def test_the_leads_32_are_never_sent_wrong_and_seldom_asked():
    """Round 2 began here: 1 wrong ("yes go ahead with redis" made a new
    session) and 17 asked."""
    got = dc.score_set(pr, dc.LEAD)
    c = got["counts"]
    assert c["wrong"] == 0, got["misses"]
    assert c["asked"] <= 19, got["misses"]
    assert c["right"] >= 13, got["misses"]


# --------------------------------------------------------------------------- #
# Finished work is still a place
# --------------------------------------------------------------------------- #
def test_a_session_closed_in_the_last_14_days_is_a_place_and_older_is_not():
    rows = pr.closed_rows(dc.CLOSED, now=dc.NOW)
    assert [r["title"] for r in rows] == ["pdf-receipts"]
    row = rows[0]
    assert row["closed"]["id"] == "pdf-receipts-1"
    assert row["task_headline"] == "Email a PDF receipt after each payment"
    # Deleted (its worktree wiped) or its folder gone: it can't reopen.
    wiped = dict(dc.CLOSED[0], wiped=True)
    assert pr.closed_rows([wiped], now=dc.NOW) == []
    assert pr.closed_rows(dc.CLOSED, now=dc.NOW, exists=lambda p: False) == []
    seen = []
    pr.closed_rows(dc.CLOSED, now=dc.NOW, exists=lambda p: seen.append(p) or True)
    assert seen[0] == "/Users/you/acme/acme-api"
    # A title that is live again is the live one, never its closed copy.
    assert pr.closed_rows(dc.CLOSED, now=dc.NOW, live=["pdf-receipts"]) == []
    # The real store writes closed_at as ISO text.
    import datetime as _dt

    iso = dict(dc.CLOSED[0])
    iso.pop("closed_at_s")
    iso["closed_at"] = _dt.datetime.fromtimestamp(dc.NOW - 3600).isoformat()
    assert [r["title"] for r in pr.closed_rows([iso], now=dc.NOW)] == ["pdf-receipts"]


def test_a_follow_up_on_closed_work_goes_back_to_it_and_says_so_first():
    rows = dc.rows_for(pr)
    [p] = pr.split(
        "The PDF receipt shows the wrong currency symbol.",
        rows,
        settings={"model": "words"},
    )
    assert p["to"]["kind"] == "session" and p["to"]["title"] == "pdf-receipts"
    assert p["to"]["revive"] == "reopen"
    assert p["to"]["closed_id"] == "pdf-receipts-1"
    assert p["why"].endswith(
        ". pdf-receipts was closed 3 days ago; it reopens and gets this."
    )


def test_a_follow_up_on_merged_and_asleep_work_says_so_first():
    rows = dc.rows_for(pr)
    [merged] = pr.split(
        "The dark mode toggle forgets the choice after a reload.",
        rows,
        settings={"model": "words"},
    )
    # Its task line's own words ("toggle", "dark"): sure (w155), it goes
    # back to theme-toggle, and says its work was merged first.
    assert merged["to"] == {
        "kind": "session",
        "title": "theme-toggle",
        "revive": "merged",
    }
    assert merged["why"].endswith(
        "theme-toggle's work was merged; this goes back to it."
    )
    [asleep] = pr.split(
        "@api-docs add the error codes", rows, settings={"model": "words"}
    )
    assert asleep["to"]["revive"] == "wake"
    assert "api-docs is asleep; it wakes and gets this." in asleep["why"]


def test_a_live_session_carries_no_revive():
    rows = dc.rows_for(pr)
    [p] = pr.split("@docs-refresh add a FAQ", rows, settings={"model": "words"})
    assert "revive" not in p["to"]


def test_the_model_path_marks_finished_work_too():
    """The model can't run here: a fake answer stands in. A place the model
    picks that is closed work says so the same way."""
    rows = dc.rows_for(pr)
    answer = json.dumps(
        {
            "pieces": [
                {
                    "text": "PDF receipts should go out for refunds too.",
                    "place": "pdf-receipts",
                    "confidence": "high",
                    "why": "same receipts work",
                }
            ]
        }
    )
    seen = []

    def ask(prompt):
        seen.append(prompt)
        return answer

    [p] = pr.split("PDF receipts should go out for refunds too.", rows, ask=ask)
    assert '"title": "pdf-receipts"' in seen[0]  # the model was shown it
    assert p["how"] == "model" and p["to"]["revive"] == "reopen"
    assert p["why"].startswith("same receipts work")
    assert "it reopens and gets this" in p["why"]


# --------------------------------------------------------------------------- #
# Never a second session for the same work without asking
# --------------------------------------------------------------------------- #
def test_one_telling_word_holds_with_the_session_first_never_a_new_session():
    rows = dc.rows_for(pr)
    # A word only flaky-ci has: flaky-ci first, and asked (w130: shared
    # words alone never send).
    [p] = pr.split(
        "tell nobody, the flaky stuff again", rows, settings={"model": "words"}
    )
    assert p["to"] is None
    assert _bare(p["choices"][0]) == {"kind": "session", "title": "flaky-ci"}
    # One word two sessions have ("csv") is held, a session first.
    [p] = pr.split(
        "Quote the CSV fields that contain newlines.", rows, settings={"model": "words"}
    )
    assert p["to"] is None
    assert p["choices"][0]["kind"] == "session"


def test_vague_words_are_held_not_made_into_a_session():
    rows = dc.rows_for(pr)
    for text in (
        "go ahead",
        "it still doesn't work",
        "revert what you just did",
    ):
        [p] = pr.split(text, rows, settings={"model": "words"})
        assert p["to"] is None, text
        assert p["why"] == "It doesn't say which work it is about."
    # "use Redis": both waiting sessions asked about Redis; held, both first.
    [p] = pr.split("use Redis", rows, settings={"model": "words"})
    assert p["to"] is None
    assert p["why"] == "billing-export and worker-schema both asked about “redis”."
    assert {c.get("title") for c in p["choices"]} == {"billing-export", "worker-schema"}


def test_work_that_names_itself_is_not_vague():
    for text in (
        "Add a 404 page to acme-web.",
        "Translate the UI into Spanish.",
        "Add a Dockerfile.",
    ):
        assert not pr.vague(text), text
    for text in ("make it faster", "go ahead", "that bug from yesterday is back"):
        assert pr.vague(text), text


def test_a_once_said_of_the_past_is_no_schedule():
    rows = dc.rows_for(pr)
    [p] = pr.split(
        "can you look at the thing we talked about this morning",
        rows,
        settings={"model": "words"},
    )
    assert p["to"] is None
    [p] = pr.split(
        "Tonight, rebuild the search index.", rows, settings={"model": "words"}
    )
    assert p["to"]["kind"] == "schedule"


def test_a_sentence_that_goes_on_stays_with_the_one_before():
    rows = dc.rows_for(pr)
    pieces = pr.split(
        "The dark mode toggle forgets the choice after a reload. "
        "It should read the system setting first.",
        rows,
        settings={"model": "words"},
    )
    assert len(pieces) == 1
    assert pieces[0]["to"]["title"] == "theme-toggle"
    assert pieces[0]["text"].endswith("It should read the system setting first.")
    # A new piece of work after it still stands alone.
    pieces = pr.split(
        "The PDF receipt has the wrong logo. Also add a 404 page to the web app.",
        rows,
        settings={"model": "words"},
    )
    assert [(p["to"] or {}).get("kind") for p in pieces] == ["session", "new"]


def test_the_flaky_one_names_flaky_ci():
    rows = dc.rows_for(pr)
    got = pr.addressed("tell the flaky one to try again", rows)
    assert got["row"]["title"] == "flaky-ci"
    assert got["body"] == "Try again"


def test_the_fresh_30_written_after_tuning_are_never_sent_wrong():
    """Scored once as written: 21 right, 5 asked (1 with one right place),
    4 WRONG ("go with postgres i guess" and "whats the status" started
    sessions, "hmm that doesnt look right" too, and new work went onto a
    waiting session's queue). Fixed, and pinned: the set is no longer unseen."""
    got = dc.score_set(pr, dc.FRESH)
    c = got["counts"]
    assert c["wrong"] == 0, got["misses"]
    assert c["right"] >= 10, got["misses"]
