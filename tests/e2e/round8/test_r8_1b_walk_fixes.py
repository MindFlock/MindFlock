"""The faults the timed walk found (docs/qa/1.0-round-8.md, "Where I had to
look, wait or press twice"), held in the real app on the round-8 fleet.

Runs after ``test_r8_1_rules`` and before the walk (``test_r8_2_walk``),
which ships; it answers nothing.
"""

from __future__ import annotations

import time

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

#: Every card's Yes and No (setupModel ANSWER_BUTTONS).
ANSWERS = ".dc-yes, .dc-no, .dcc-yes, .dcc-no, .corner-yes, .corner-no"

#: The answer buttons a toast sits on: each visible one whose centre (or a
#: corner, 6 px in) is under a toast rather than the button.
COVERED = r"""
(sel) => {
  const out = [];
  for (const b of document.querySelectorAll(sel)) {
    const r = b.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const pts = [[r.x + r.width / 2, r.y + r.height / 2], [r.x + 6, r.y + 6],
                 [r.right - 6, r.y + 6], [r.x + 6, r.bottom - 6], [r.right - 6, r.bottom - 6]];
    for (const [x, y] of pts) {
      const top = document.elementFromPoint(x, y);
      const t = top && top.closest && top.closest(".ui-toast");
      if (t) { out.push((b.innerText || b.className).slice(0, 40) + " under " + (t.innerText || "").replace(/\s+/g, " ").slice(0, 60)); break; }
    }
  }
  return out;
}
"""

NUDGE = "A session needs you"


def _watch(page, seconds: float) -> tuple:
    """Look every 150 ms for ``seconds``: the answers a toast covered, and
    whether the notifications nudge showed at all."""
    covered, nudged = [], False
    end = time.time() + seconds
    while time.time() < end:
        covered += page.evaluate(COVERED, ANSWERS)
        nudged = nudged or page.locator(".ui-toast", has_text=NUDGE).count() > 0
        time.sleep(0.15)
    return sorted(set(covered)), nudged


# --------------------------------------------------------------------------- #
# Walk item 4: the "A session needs you · Turn on" nudge covered the Yes.
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_the_nudge_never_covers_a_cards_yes_or_no_on_needs_you(fleet, surface, kind):
    """On a card to check, the tall card whose Yes sits low (as in the walk:
    the row's status icon opens it), at 1280 and at 390 px."""
    check = [c for c in fleet.decisions()["cards"] if c.get("band") == "to_check"]
    assert check, "the fleet has no card to check"
    page = surface(kind, "#needs-you/" + check[0]["id"])
    card = page.locator("#decisions-view article.dc-card[data-size=full]").first
    expect(card.locator(".dc-yes, .dcc-yes").first).to_be_visible(timeout=15_000)
    covered, _ = _watch(page, 2.0)
    # Not now (J): its toast comes in under the others and pushes them up,
    # as the answers' toasts did in the walk. Nothing is decided.
    page.keyboard.press("j")
    more, _ = _watch(page, 3.0)
    covered += more
    assert not covered, covered
