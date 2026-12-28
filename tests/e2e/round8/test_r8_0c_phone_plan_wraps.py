"""The phone's plan: a wide code line scrolls inside its own block, and
every ordinary line wraps (judge 8, finding 8).

On the phone page at 390 px, a plan card drawn by the page's own planEl
(mobile-stack.js) with a 200-character code line, a long paragraph, a long
list item and a long inline path: no ordinary line is wider than the screen,
the code block scrolls sideways on its own, and the page never does.

Reads only: the card is drawn into the page, nothing is sent.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

CODE = "bucket = TokenBucket(" + ", ".join("arg%02d=%d" % (i, i) for i in range(20))
CODE = (CODE + ", " + "x" * 200)[:200]
PLAN = "\n".join(
    [
        "# Per-key rate limiter",
        "",
        "## Steps",
        "1. Add a token bucket per API key in app/ratelimit.py, refilled every"
        " second from the limit of the key's plan as stored in its settings.",
        "2. Answer **429** with a `Retry-After` header and a JSON body that says"
        " when to try again.",
        "   - Test the bucket and the header, with a clock that is moved by hand.",
        "",
        "```python",
        CODE,
        "```",
        "",
        "Keep `app/services/ratelimit/buckets/token_bucket_with_a_name_that_never"
        "_breaks_by_itself.py` as it is, and say so in the pull request.",
    ]
)

#: The two cards a plan is drawn on: Go through them (the stack, a flex
#: column) and a session's own card (mobile-work.js, a grid).
CARDS = {
    "stack": (
        "v1s",
        '<div class="v1s-scroll"><div class="v1s-cardbox">'
        '<article class="v1s-card"></article></div></div>',
        "v1s-plan",
    ),
    "session": (
        "wk",
        '<div class="wk-cardbox"><article class="wk-card"></article></div>',
        "v1s-plan wk-plan",
    ),
}

_DRAW = """([text, cls, inner, planCls]) => {
  const host = document.createElement('section');
  host.className = cls;
  host.id = 'r8-plan-test';
  host.style.cssText = 'position:fixed;inset:0;z-index:99999;overflow:auto;background:var(--bg)';
  host.innerHTML = inner;
  host.querySelector('article').appendChild(
    window.MindFlockStack.planEl({ found: true, text: text, source: 'screen' }, null, planCls));
  document.body.appendChild(host);
}"""

_MEASURE = """() => {
  const vw = document.documentElement.clientWidth;
  const host = document.getElementById('r8-plan-test');
  const wide = [];
  for (const el of host.querySelectorAll('.v1s-plan-p, .v1s-plan-li, .v1s-plan-h')) {
    const r = el.getBoundingClientRect();
    if (r.right > vw + 0.5 || el.scrollWidth > el.clientWidth + 1) wide.push(el.textContent.slice(0, 40));
  }
  const code = host.querySelector('.v1s-plan-code');
  const cr = code.getBoundingClientRect();
  const body = host.querySelector('.v1s-plan-body');
  return {
    vw: vw,
    wide: wide,
    code_right: cr.right,
    code_scrolls: code.scrollWidth > code.clientWidth + 20,
    body_scrolls_x: body.scrollWidth > body.clientWidth + 1,
    host_scrolls_x: host.scrollWidth > host.clientWidth + 1,
    page_scrolls_x: document.documentElement.scrollWidth > vw + 1,
  };
}"""


@pytest.mark.parametrize("card", sorted(CARDS))
def test_a_wide_code_line_scrolls_in_its_block_and_plain_lines_wrap(surface, card):
    assert len(CODE) == 200
    page = surface("phone")
    page.wait_for_function(
        "() => !!(window.MindFlockStack && window.MindFlockStack.planEl)"
    )
    cls, inner, plan_cls = CARDS[card]
    page.evaluate(_DRAW, [PLAN, cls, inner, plan_cls])
    expect(page.locator("#r8-plan-test .v1s-plan-code")).to_be_visible()
    got = page.evaluate(_MEASURE)
    assert got["vw"] <= 390, got
    assert got["wide"] == [], "lines wider than the screen: %s" % json.dumps(got)
    assert got["code_right"] <= got["vw"], got
    assert got["code_scrolls"], got  # the code line scrolls inside its block
    assert not got["body_scrolls_x"], got
    assert not got["host_scrolls_x"] and not got["page_scrolls_x"], got
