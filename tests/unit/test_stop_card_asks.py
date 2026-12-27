"""A route stop that waits for you leads with what it asks (judge 4, daily 4).

Its headline is the stop's ask ("Look over the new guide"); the words that
came with it (the stop's note, the agent's) are its Look at line, under it.
"How to check" lists only steps, never a document's headings. The desktop's
big card and the phone both print the server's headline and Look at line
(frontend lib/cardFace servedHeadline, mobile-stack.js ``headline``).
"""

from __future__ import annotations

from backend.web.core import decisions as D
from tests.unit.test_decisions import NOW, _row


def _stop(text, items=(), step_title="Look over the new guide", kind="you"):
    w = {
        "kind": "flight_you",
        "title": "docs-refresh",
        "since": NOW - 60,
        "text": text,
        "flight": {
            "id": "f2",
            "step": "s1",
            "kind": kind,
            "step_title": step_title,
            "plan_name": "Docs refresh",
            "items": list(items),
        },
    }
    cards = [c for c in D.build([_row("docs-refresh")], [w], now=NOW)]
    return [c for c in cards if c["kind"] in ("stop", "verify_stop")][0]


def _how(card):
    return [f for f in card["folds"] if f.get("id") == "how"]


def test_it_leads_with_the_stops_ask_and_the_words_come_under_it():
    c = _stop("Read docs/getting-started.md", ["Install", "Run", "Deploy"])
    assert c["headline"] == "Look over the new guide"
    assert c["look_at"] == {"text": "Read docs/getting-started.md"}
    pub = D.public(c)
    assert pub["headline"] == "Look over the new guide"
    assert pub["look_at"]["text"] == "Read docs/getting-started.md"


def test_how_to_check_never_lists_a_documents_headings():
    c = _stop("Read docs/getting-started.md", ["Install", "Run", "Deploy"])
    assert _how(c) == []
    c = _stop("Re-run CI", ["## Setup", "Checks:", "Open the CI page and re-run it"])
    (how,) = _how(c)
    assert how["body"] == "Open the CI page and re-run it" and how["counts"] == "1"


def test_with_no_words_of_its_own_the_first_step_is_the_look_at_line():
    c = _stop("", ["Install", "Open the guide and follow it"])
    assert c["headline"] == "Look over the new guide"
    assert c["look_at"] == {"text": "Open the guide and follow it"}


def test_words_that_name_the_stop_lead_as_they_are():
    # A failed stop: its sentence says which stop and why.
    c = _stop("Look over the new guide failed: the file is gone")
    assert c["headline"] == "Look over the new guide failed: the file is gone"
    assert c["look_at"] is None


def test_a_stop_with_no_name_leads_with_its_words():
    c = _stop("Re-run CI", step_title="")
    assert c["headline"] == "Re-run CI"


def test_a_verify_stop_keeps_its_count():
    c = _stop("Check 2 steps", ["Open the app", "Sign in"], "Verify", kind="verify")
    assert c["kind"] == "verify_stop"
    assert c["headline"] == "Check 2 steps"
    assert c["look_at"] == {"text": "Open the app"}
