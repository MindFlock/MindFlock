"""A sentence that may not have reached its agent, and an agent whose screen
MindFlock doesn't read (docs/qa/never-lose-a-sentence.md, all-agents-words.md).

1. A person's send to a paused session does not go, and the server keeps the
   words (core/send_outcome ``keep``). Needs you has its card, with Send
   again and Leave it, at 1280 and at 390; the session's row says the
   server's sentence; Leave it takes it off the list everywhere.
2. An idle row of an agent whose screen MindFlock doesn't read (34 of the 44:
   ``capabilities`` ``activity``) says so instead of "ready for your next
   message". The round-8 fleet runs only the stub claude, which is read, so
   the page's ``/api/providers`` answer is the server's own with claude's
   ``activity`` row turned to an unread agent's: the rows, the cache and
   the words are the app's.
"""

from __future__ import annotations

import json
import time

import pytest

from tests.e2e.round8._fleet import settle

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "docs-refresh"
WORDS = "Split the export by month and keep the old endpoint working"


def _wait(fn, secs, what):
    until = time.time() + secs
    while time.time() < until:
        got = fn()
        if got:
            return got
        time.sleep(0.5)
    raise AssertionError("timed out waiting for " + what)


def _unsent(fleet):
    return next(
        (
            c
            for c in fleet.decisions()["cards"]
            if c.get("kind") == "unsent"
            and (c.get("session") or {}).get("title") == TITLE
        ),
        None,
    )


@pytest.fixture(scope="module")
def kept(fleet):
    """docs-refresh paused, a person's line sent to it and kept; resumed after."""
    settle(fleet)
    status, body = fleet.post("/api/instances/%s/pause" % TITLE)
    assert status < 300, (status, body)
    _wait(lambda: (fleet.row(TITLE) or {}).get("status") == "paused", 60, "the pause")
    status, body = fleet.post(
        "/api/instances/%s/send" % TITLE, {"text": WORDS, "dialog_safe": True}
    )
    assert status == 409 and body.get("kept") is True, (status, body)
    card = _wait(lambda: _unsent(fleet), 30, "the unsent card")
    yield card
    if _unsent(fleet):
        fleet.post(
            "/api/instances/%s/unsure/arrived" % TITLE,
            {
                "kept_id": (fleet.row(TITLE) or {})
                .get("queue", {})
                .get("kept", [{}])[0]
                .get("id", "")
            },
        )
    fleet.post("/api/instances/%s/resume" % TITLE)


def test_the_unsent_card_on_the_phone(kept, fleet, surface):
    page = surface("phone")
    page.evaluate(
        "(id) => { location.hash = '#needs-you/' + encodeURIComponent(id); }",
        kept["id"],
    )
    card = page.locator("#v1-stack .v1s-card").first
    expect(card).to_have_attribute("data-card", kept["id"], timeout=20_000)
    expect(card).to_contain_text("didn't reach the agent")
    expect(card).to_contain_text(WORDS)
    # The phone's two answers sit under the card, in the stack (as for every
    # card): what each does is in its name.
    stack = page.locator("#v1-stack")
    expect(stack.get_by_role("button", name="Send again")).to_be_visible()
    expect(stack.get_by_role("button", name="Leave it")).to_be_visible()


def test_the_unsent_card_on_the_desk_and_the_row_then_leave_it(kept, fleet, surface):
    page = surface("desk", "#needs-you/" + TITLE)
    card = page.locator("#decisions-view article.dc-card[data-size=full]").first
    expect(card.locator(".dc-session")).to_contain_text(TITLE, timeout=20_000)
    expect(card).to_contain_text("didn't reach the agent")
    again = card.get_by_role("button", name="Send again")
    leave = card.get_by_role("button", name="Leave it")
    expect(again).to_be_visible()
    expect(leave).to_be_visible()
    # The row says the server's sentence, not its old state.
    row = page.locator("#sidebar li.inst[data-title='%s']" % TITLE)
    expect(row.locator(".row-ask")).to_contain_text(
        "didn't reach the agent", timeout=15_000
    )
    time.sleep(0.6)  # no answer for 500 ms after a card shows (askGuard.ts)
    leave.click()
    _wait(lambda: _unsent(fleet) is None, 20, "the card to go")
    assert not ((fleet.row(TITLE) or {}).get("queue") or {}).get("kept")
    # The row's line goes with the answer (the queue's change refetches the
    # rows): no line of it says so any more; the line itself may go.
    expect(row.locator(".row-ask", has_text="didn't reach the agent")).to_have_count(
        0, timeout=10_000
    )


UNREAD = "MindFlock can't see when Claude Code is waiting for you: open it to check."


def test_an_idle_row_of_an_agent_whose_screen_isnt_read_says_so(
    fleet, surface, _browser
):
    settle(fleet)
    providers = fleet.get("/api/providers")
    for p in providers.get("providers") or []:
        if p.get("name") == "claude":
            for r in p.get("capabilities") or []:
                if r.get("feature") == "activity":
                    r["has"], r["words"] = False, UNREAD
    page = surface("desk", "#home")
    page.route(
        "**/api/providers",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(providers)
        ),
    )
    page.reload()
    row = page.locator("#sidebar li.inst[data-title='worker-api']")
    expect(row.locator(".row-ask")).to_have_text(UNREAD, timeout=20_000)
    # A working row stays Working: the screen changing is what is read.
    working = page.locator("#sidebar li.inst[data-title='api-auth'] .row-ask")
    assert UNREAD not in working.all_inner_texts()
