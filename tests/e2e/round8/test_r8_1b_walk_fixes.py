"""The faults the timed walk found (docs/qa/1.0-round-8.md, "Where I had to
look, wait or press twice"), held in the real app on the round-8 fleet.

Runs after ``test_r8_1_rules`` and before the walk (``test_r8_2_walk``),
which ships; it answers nothing.
"""

from __future__ import annotations

import re
import time
from urllib.parse import quote

import pytest

from tests.e2e.round8._fleet import wait_for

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


def test_a_link_opens_its_card_at_once(fleet, surface):
    """``#needs-you/<session>`` typed over another view, before that session's
    prompt was read: the first card of the list showed, and stayed."""
    # Its question is asked again if a check before this one answered it: the
    # corner card's Y (test_r8_1_rules) answers whichever session is in it.
    fleet.set_screen("worker-schema", "choose")
    wait_for(
        lambda: any(
            (c.get("session") or {}).get("title") == "worker-schema"
            for c in fleet.decisions()["cards"]
        ),
        20,
        what="worker-schema to ask its question",
    )
    for wait in (50, 900):
        page = surface("desk", "")
        expect(page.locator("li.inst[data-title='worker-schema']")).to_be_visible(
            timeout=15_000
        )
        page.wait_for_timeout(wait)
        page.evaluate("location.hash = '#needs-you/worker-schema'")
        top = page.locator("#decisions-view article.dc-card[data-size=full]").first
        expect(top.locator(".dc-session")).to_have_text("worker-schema", timeout=1_000)


# --------------------------------------------------------------------------- #
# Walk item 4: the "A session needs you · Turn on" nudge covered the Yes.
# --------------------------------------------------------------------------- #
def test_a_link_with_a_cards_id_opens_that_card(fleet, surface):
    """A notification's link names one card by its id. "Two sessions change
    one file" opened the first card of the list instead."""
    cards = fleet.decisions()["cards"]
    assert any(c["kind"] == "overlap" for c in cards), [c["kind"] for c in cards]
    wrong = []
    page = surface("desk", "#needs-you")
    for c in cards:
        page.goto(page.url.split("#")[0] + "#terminals")
        page.goto(page.url.split("#")[0] + "#needs-you/" + quote(c["id"], safe=""))
        top = page.locator("#decisions-view article.dc-card[data-size=full]").first
        name = (c.get("session") or {}).get("title") or c.get("subject") or ""
        # That card is named by its two sessions, not by its project.
        want = "both change" if c["kind"] == "overlap" else "^%s\\b" % re.escape(name)
        try:
            expect(top).to_have_attribute("aria-label", re.compile(want), timeout=8_000)
        except AssertionError:
            wrong.append((c["kind"], name, top.get_attribute("aria-label")))
    assert not wrong, wrong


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


# --------------------------------------------------------------------------- #
# Fault 4: Running by itself at 390 px lost its tabs and cut rows to "S. W."
# --------------------------------------------------------------------------- #
#: Each "Agents working with no route" row's words that are cut short (their
#: box narrower than the words in it).
CUT = r"""
() => [...document.querySelectorAll("section.rbi li.rbi-row[data-group=working]")].flatMap(li =>
  [...li.querySelectorAll(".rbi-name, .rbi-sub, .rbi-line")]
    .filter(e => e.scrollWidth > e.clientWidth + 1)
    .map(e => li.dataset.row + ": " + e.className + " shows " + Math.round(e.clientWidth) + " of " + e.scrollWidth + " px"))
"""


def test_running_by_itself_at_390_keeps_its_tabs_and_whole_rows(fleet, surface):
    """The Saved / Running by itself / Canvas tabs stay on screen (the lower
    bar folds them into its ▾ at this width), and a row of an agent working
    with no route shows its task and its line whole, on two lines."""
    page = surface("narrow", "#routes/running")
    expect(page.locator("section.rbi")).to_be_visible(timeout=15_000)
    working = page.locator("section.rbi li.rbi-row[data-group=working]")
    expect(working.first).to_be_visible(timeout=10_000)
    tabs = page.locator("#routes-page .rp-page-tabs")
    expect(tabs).to_be_visible()
    expect(page.locator("button.rp-tab")).to_have_count(3)
    for word in ("Saved", "Running by itself", "Canvas"):
        expect(tabs.get_by_role("button", name=re.compile(word))).to_be_visible()
    assert not page.evaluate(CUT), page.evaluate(CUT)
    tabs.get_by_role("button", name=re.compile("Saved")).click()
    expect(page.locator("#routes-page")).to_have_attribute("data-tab", "saved")
    # At 1280 the bar has room: the tabs are there and only there.
    desk = surface("desk", "#routes/running")
    expect(desk.locator(".mf-bar--lower .rp-tabs")).to_be_visible(timeout=15_000)
    expect(desk.locator("#routes-page .rp-page-tabs")).to_have_count(0)
    expect(desk.locator("button.rp-tab")).to_have_count(3)


# --------------------------------------------------------------------------- #
# T-176 in the top box: several @names go to each of them (already so; kept)
# --------------------------------------------------------------------------- #
def test_the_top_box_sends_several_names_to_each_of_them(fleet, surface):
    """ "@api-auth @worker-ui …" in the top box says it goes to both, and
    Enter sends the words, names taken off, to each and starts none."""
    titles = {r["title"] for r in fleet.rows()}
    sent_before = len(fleet.get("/api/router").get("items") or [])
    page = surface("desk", "")
    page.locator("#palette-btn").click()
    box = page.locator("#palette-input")
    expect(box).to_be_visible(timeout=10_000)
    box.type("@api-auth @worker-ui pull the latest main")
    expect(page.locator("[data-row=dispatch] .tbx-sub")).to_contain_text(
        "api-auth and worker-ui", timeout=10_000
    )
    box.press("Enter")
    items: list = []
    for _ in range(40):
        items = (fleet.get("/api/router").get("items") or [])[sent_before:]
        if len(items) >= 2:
            break
        time.sleep(0.5)
    assert sorted(i["target"] for i in items) == ["api-auth", "worker-ui"], items
    # (The top box tidies a thought: its first letter becomes a capital.)
    assert {i["text"].lower() for i in items} == {"pull the latest main"}, items
    assert {r["title"] for r in fleet.rows()} == titles
    # worker-ui is working, so the stub never shows the sentence in its box:
    # it is kept as unconfirmed, then let go. That card must come and go
    # here, not under the next test's count.
    fleet.settle_sends(["api-auth", "worker-ui"])


# --------------------------------------------------------------------------- #
# Fault 6: a key in a card's first half second was dropped without a sign
# --------------------------------------------------------------------------- #
#: Opens one card, waits until it is on top, focuses it and notes when it
#: showed and when the next key comes (ms, the page's clock).
OPEN_CARD = r"""
async (t) => {
  window.__keyAt = 0;
  window.addEventListener("keydown", (e) => { window.__keyAt = window.__keyAt || e.timeStamp; }, { capture: true, once: true });
  location.hash = "#needs-you/" + t;
  const t0 = performance.now();
  const sel = "#decisions-view article.dc-card[data-size=full]";
  for (;;) {
    const s = document.querySelector(sel + " .dc-session");
    if (s && s.textContent.includes(t)) break;
    if (performance.now() - t0 > 10000) return 0;
    await new Promise((r) => requestAnimationFrame(r));
  }
  // The sign lasts until the guard is over: noted as it comes, so a slow
  // machine cannot look too late.
  new MutationObserver(() => {
    if (document.querySelector(sel + "[data-not-yet]")) window.__marked = true;
  }).observe(document.body, { attributes: true, subtree: true, attributeFilter: ["data-not-yet"] });
  document.querySelector(sel).focus();
  return (window.__shownAt = performance.now());
}
"""


#: A busy machine: the page is stuck for 600 ms after the card was drawn and
#: before it is on the screen.
STUCK = r"""
(t) => {
  const see = new MutationObserver(() => {
    const s = document.querySelector("#decisions-view article.dc-card[data-size=full] .dc-session");
    if (!s || !s.textContent.includes(t)) return;
    see.disconnect();
    const end = performance.now() + 600;
    while (performance.now() < end);
  });
  see.observe(document.body, { attributes: true, childList: true, subtree: true, characterData: true });
}
"""


@pytest.mark.parametrize("busy", [False, True], ids=["calm", "busy"])
def test_a_key_in_a_cards_first_half_second_shows_it_was_not_taken(
    fleet, surface, busy
):
    """A plain Y pressed before the card's guard is over answers nothing
    and says nothing, and the card's buttons dim until it takes answers;
    the next Y is taken. (Plain Y on a card whose Yes sends work out only
    says why it does not press, so nothing goes out either way.) On a busy
    machine too: the half second counts from when the card is on the screen
    (lib/fromPaint). The list is counted before and after, so it starts
    from one that holds still: no send of an earlier test still settling
    (its "Did your message arrive?" card came and went mid-test in CI)."""
    fleet.settle_sends()
    d = fleet.decisions()
    outward = [
        c
        for c in d["cards"]
        if (c.get("yes") or {}).get("outward")
        and not c["yes"].get("careful")
        and (c.get("session") or {}).get("title")
    ]
    assert len(outward) >= 2, [c.get("key") for c in d["cards"]]
    page = surface("desk", "#needs-you")
    expect(page.locator("#dc-count")).to_have_text(str(d["count"]), timeout=15_000)
    t = outward[1]["session"]["title"]
    if busy:
        page.evaluate(STUCK, t)
    shown = page.evaluate(OPEN_CARD, t)
    assert shown, "the card never came up"
    page.keyboard.press("y")
    card = page.locator("#decisions-view article.dc-card[data-size=full]").first
    marked = page.evaluate("() => window.__marked === true")
    early = page.evaluate("() => window.__keyAt - window.__shownAt")
    assert early < 450, "the key came %d ms after the card: past the guard" % early
    assert marked, "a key inside the guard left no sign on the card"
    opacity = card.locator("button.dc-yes").evaluate("e => getComputedStyle(e).opacity")
    assert float(opacity) < 0.6, opacity
    expect(card.locator("p.dc-said")).to_have_count(0)
    expect(card).not_to_have_attribute("data-not-yet", "", timeout=1_000)
    page.keyboard.press("y")
    expect(card.locator("p.dc-said")).to_be_visible(timeout=2_000)
    assert fleet.decisions()["count"] == d["count"]
