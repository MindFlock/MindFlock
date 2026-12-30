"""A question in steps stays on Needs you through its steps, opened the way
the owner opened it: a click on its row in the list, other sessions' cards
waiting, step 1 answered from the card's block by mouse and by its number
key, at 1500 x 950.

The owner's try of update 2b (real claude, three of three): 0.09 to 0.14 s
after step 1 went, another session's card was on top while the first still
waited at step 2 in its terminal. The stub's ``steps`` screen asks Claude
Code 2.1.358's two questions (scripts/mfpreview/stub_agent.py).

Runs after ``test_r8_1c`` and before the walk; it puts ``worker-schema``
back to its question (screen ``choose``) when done.
"""

from __future__ import annotations

import json
import re
import time

import pytest

from tests.e2e.round8._fleet import wait_for

expect = pytest.importorskip("playwright.sync_api").expect

WHO = "worker-schema"
STEP1 = "Which colour should the button be?"
STEP2 = "How big should it be?"
TOP = "#decisions-view article.dc-card[data-size=full]"


def _mine(fleet) -> list:
    return [
        c
        for c in fleet.decisions()["cards"]
        if (c.get("session") or {}).get("title") == WHO
    ]


def _asking(fleet, words: str) -> bool:
    return any(words in json.dumps(c) for c in _mine(fleet))


def _ask_again(fleet) -> None:
    """``worker-schema`` asks its two questions from step 1."""
    fleet.set_screen(WHO, "idle")
    # Its card gone: the stub has seen "idle" (it looks every 2 s), so
    # "steps" starts again at step 1.
    wait_for(lambda: not _mine(fleet), 30, what=WHO + " to stop asking")
    fleet.set_screen(WHO, "steps")
    try:
        wait_for(lambda: _asking(fleet, "colour"), 30, what=WHO + " to ask step 1")
    except AssertionError:
        raise AssertionError(
            "no step 1 card: %s; screen: %s"
            % (
                json.dumps(_mine(fleet))[:1500],
                {
                    "dialog": fleet.get("/api/instances/%s/dialog" % WHO),
                    "output": str(fleet.get("/api/instances/%s/output" % WHO))[-1500:],
                },
            )
        )


@pytest.mark.parametrize("how", ["mouse", "key"])
def test_a_question_in_steps_stays_on_top_after_step_1(fleet, surface, how):
    try:
        _ask_again(fleet)
        others = [
            c
            for c in fleet.decisions()["cards"]
            if (c.get("session") or {}).get("title") not in (WHO, None)
        ]
        assert others, "no other session's card waits"
        page = surface("desk", "#needs-you")
        page.set_viewport_size({"width": 1500, "height": 950})
        row = page.locator("#dc-queue-col button.dc-q-btn", has_text=WHO).first
        expect(row).to_be_visible(timeout=15_000)
        row.click()
        top = page.locator(TOP).first
        expect(top.locator(".dc-session")).to_have_text(WHO, timeout=5_000)
        expect(top).to_contain_text(STEP1, timeout=10_000)
        # Read, as a person would: past the half second a card ignores after
        # it changes, and past the server's own card catching up with the
        # new question (its words change under the card for a moment).
        page.wait_for_timeout(2_000)
        if how == "mouse":
            top.locator("button", has_text="Blue").first.click()
        else:
            page.keyboard.press("1")
        # Watch the card on top every 40 ms for 4 s: it is this session's,
        # going on to step 2, never another session's.
        seen, end = [], time.time() + 4.0
        while time.time() < end:
            name = page.evaluate(
                "(s) => { const c = document.querySelector(s);"
                " const n = c && c.querySelector('.dc-session');"
                " return n ? n.textContent.trim() : '' }",
                TOP,
            )
            if name and (not seen or seen[-1][1] != name):
                seen.append((round(4.0 - (end - time.time()), 2), name))
            time.sleep(0.04)
        assert [n for _t, n in seen] == [WHO], seen
        expect(top).to_contain_text(STEP2, timeout=6_000)
        assert (
            re.search(r"\bstep 2\b", top.inner_text(), re.I)
            or STEP2 in top.inner_text()
        )
    finally:
        fleet.set_screen(WHO, "choose")
