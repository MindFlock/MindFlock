"""Your list, Couldn't do and Left over start 12px in (lead, update 7 (c)).

On a wide window Needs you's list takes the sidebar's place (body
.needs-you-rail), and the view drops its left padding for the rail's edge.
That rail is only on the waiting tab: the rule was on every tab, so Your
list's words touched the window's edge and Left over carried a padding of
its own to undo it. The rule now names the waiting tab (Decisions.css), and
each of the three tabs starts 12px in, at 1440 (the rail's width) and at
390 (no rail).
"""

from __future__ import annotations

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS

expect = pytest.importorskip("playwright.sync_api").expect

#: Below the tabs: where the leftmost box starts (the content's edge) and
#: where the leftmost words start, in the window.
EDGES = """() => {
  const view = document.querySelector('#decisions-view');
  const tabs = document.querySelector('#dc-tabs');
  if (!view || !tabs) return null;
  const under = tabs.getBoundingClientRect().bottom - 1;
  const seen = (b) => b && b.width > 0 && b.height > 0 && b.top >= under && b.top < innerHeight;
  let box = null;
  for (const el of view.querySelectorAll('*')) {
    if (tabs.contains(el)) continue;
    const b = el.getBoundingClientRect();
    if (seen(b) && (!box || b.left < box.left)) box = { left: b.left, what: el.id || el.className || el.tagName };
  }
  let words = null;
  const walk = document.createTreeWalker(view, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = walk.nextNode())) {
    const el = n.parentElement;
    if (!n.textContent.trim() || !el || tabs.contains(el)) continue;
    const r = document.createRange();
    r.selectNodeContents(n);
    const b = r.getClientRects()[0];
    if (seen(b) && (!words || b.left < words.left)) words = { left: b.left, text: n.textContent.trim().slice(0, 48) };
  }
  return { box, words };
}"""


@pytest.mark.parametrize("width", [1440, 390])
def test_your_list_couldnt_do_and_left_over_start_12px_in(
    mf_server, page, open_app, width
):
    page.set_viewport_size({"width": width, "height": 844})
    open_app(mf_server, "/#your-list")
    tabs = page.locator("#dc-tabs")
    expect(tabs).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    rail = page.evaluate("document.body.classList.contains('needs-you-rail')")
    # The case the rule is about: the rail's class is on at 1440, off at 390.
    assert rail is (width == 1440), (width, rail)
    for name in ("Your list", "Couldn’t do", "Left over"):
        tabs.get_by_role("tab", name=name).click()
        expect(tabs.get_by_role("tab", name=name)).to_have_attribute(
            "aria-selected", "true"
        )
        page.wait_for_timeout(300)
        at = page.evaluate(EDGES)
        assert at and at["box"] and at["words"], (
            "%s: nothing drawn under the tabs" % name
        )
        box, words = at["box"], at["words"]
        assert abs(box["left"] - 12) <= 1, "%s at %d px: %r starts %.1f px in" % (
            name,
            width,
            box["what"],
            box["left"],
        )
        assert words["left"] >= 11, "%s at %d px: %r is %.1f px from the edge" % (
            name,
            width,
            words["text"],
            words["left"],
        )
