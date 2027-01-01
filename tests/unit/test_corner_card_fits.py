"""The corner card keeps everything it shows inside itself and the window,
at the four windows the round-8 walks use (1500 x 950, 1280 x 720,
1024 x 640) and on a phone-wide window (390): the whole card, the line it
folds to, and the narrow line at a 200 % window.

The folded line once pushed Answer and Later past the card's edge, outside
the window at 1280 and 1500 px, once THE count ("10 need you") joined it
(round8 r8_1e/r8_1f: "element is outside of the viewport"). This lays the
card out with the built stylesheet in Chrome, as CornerCard.tsx draws it,
with the longest words it shows, and measures every button.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"


def _chrome() -> str:
    env = os.environ.get("MF_CHROME", "")
    if env and Path(env).exists():
        return env
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from mfpreview.shots import chrome_binary

        return chrome_binary() or ""
    except Exception:  # noqa: BLE001 — no Chrome here
        return ""
    finally:
        sys.path.remove(str(ROOT / "scripts"))


# CornerCard.tsx's markup (btnClass: "btn btn-<tier> btn-sm"; quiet → ghost).
NEED = '<button type="button" class="btn btn-ghost btn-sm corner-need">10 need you</button>'
ANSWER = '<button type="button" class="btn btn-%s btn-sm corner-answer">Answer</button>'
LATER_X = (
    '<button type="button" class="btn btn-ghost btn-sm btn-icon corner-later" '
    'aria-label="Later"><svg width="12" height="12" viewBox="0 0 12 12"></svg></button>'
)
HEAD = (
    '<div class="corner-head"><span class="agent-logo" style="width:16px;height:16px;'
    'display:inline-block;flex:none"></span><b class="corner-title">%s</b>'
    '<span class="corner-when">asks you · 12 minutes ago</span>%s</div>'
)
TITLE = "billing-export-nightly-worker"
WHOLE = (
    HEAD
    % (
        TITLE,
        '<button type="button" class="btn btn-ghost btn-sm corner-later-text">Later</button>',
    )
    + '<a class="corner-project" href="#projects/p1">Invoices for the spring launch</a>'
    + '<div class="corner-headline" data-fits="true">May I run the migration that '
    "splits the export table by month and keeps the old endpoint answering?</div>"
    + '<div class="corner-buttons">'
    + NEED
    + '<span class="corner-sp"></span>'
    + '<button type="button" class="btn btn-secondary btn-sm corner-no">No thanks</button>'
    + '<button type="button" class="btn btn-primary btn-sm corner-yes">Sure, just this once</button>'
    + ANSWER % "secondary"
    + "</div>"
)
FOLD = HEAD % (TITLE, NEED + ANSWER % "primary" + LATER_X)

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<link rel="stylesheet" href="%s"><link rel="stylesheet" href="%s"></head>
<body><aside class="corner-card" data-place="%s" %s role="group">%s</aside></body></html>"""

MEASURE = """() => {
  const card = document.querySelector('.corner-card');
  const box = (el) => { const r = el.getBoundingClientRect();
    return {l: r.left, r: r.right, t: r.top, b: r.bottom, w: r.width, h: r.height}; };
  // What the button draws (its words, its icon) past its own inner edges.
  // Not scrollWidth: a button's wider press area (a ::before) counts there.
  const cut = (b) => { const rg = document.createRange(); rg.selectNodeContents(b);
    const c = rg.getBoundingClientRect(), o = b.getBoundingClientRect();
    const bl = b.clientLeft, inner = {l: o.left + bl, r: o.left + bl + b.clientWidth};
    return c.width > 0 && (c.left < inner.l - 0.5 || c.right > inner.r + 0.5)
      || (b.textContent.trim() && b.scrollWidth > b.clientWidth + 1 && getComputedStyle(b).textOverflow === 'ellipsis'); };
  return {card: box(card), win: {w: innerWidth, h: innerHeight},
    buttons: Array.from(card.querySelectorAll('button')).map((b) => ({
      name: b.className.split(' ').pop(), ...box(b), cut: cut(b)}))};
}"""

SIZES = [(1500, 950), (1280, 720), (1024, 640), (390, 844)]
SHAPES = {
    "whole-bottom": ("bottom", "", WHOLE),
    "whole-top": ("top", "", WHOLE),
    "folded": ("bottom", 'data-fold="true"', FOLD),
    "folded-narrow": ("top", 'data-fold="true" data-narrow="true"', FOLD),
}


#: Letters as this machine draws them, 15 % wider (Linux's fonts against a
#: Mac's: CI's Chrome put Later 4 px past the folded narrow line's edge),
#: and far wider (a person's large or wide font): the card holds its buttons
#: whole at every one, shrinking or wrapping, never overflowing.
LETTERS = {"this-font": "", "15pct-wider": "0.08em", "much-wider": "0.3em"}


@pytest.mark.skipif(not _chrome(), reason="no Chrome (set MF_CHROME)")
@pytest.mark.parametrize("letters", list(LETTERS))
def test_every_button_is_inside_the_card_and_the_window(tmp_path, letters):
    spacing = LETTERS[letters]
    page = (
        PAGE.replace(
            "</head>", "<style>*{letter-spacing:%s !important}</style></head>" % spacing
        )
        if spacing
        else PAGE
    )
    from playwright.sync_api import sync_playwright

    bad = []
    seen = 0
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=_chrome())
        try:
            for name, (place, attrs, body) in SHAPES.items():
                f = tmp_path / (name + ".html")
                f.write_text(
                    page
                    % (
                        (STATIC / "theme.css").as_uri(),
                        (STATIC / "style.css").as_uri(),
                        place,
                        attrs,
                        body,
                    )
                )
                for w, h in SIZES:
                    pg = b.new_page(viewport={"width": w, "height": h})
                    pg.goto(f.as_uri())
                    got = pg.evaluate(MEASURE)
                    pg.close()
                    c, win = got["card"], got["win"]
                    where = "%s at %dx%d" % (name, w, h)
                    if (
                        c["l"] < 0
                        or c["t"] < 0
                        or c["r"] > win["w"]
                        or c["b"] > win["h"]
                    ):
                        bad.append((where, "card outside the window", c))
                    for btn in got["buttons"]:
                        seen += 1
                        if btn["w"] < 1 or btn["h"] < 1:
                            bad.append((where, btn["name"], "not drawn"))
                        elif (
                            btn["l"] < c["l"] - 0.5
                            or btn["r"] > c["r"] + 0.5
                            or btn["t"] < c["t"] - 0.5
                            or btn["b"] > c["b"] + 0.5
                        ):
                            bad.append(
                                (where, btn["name"], "past the card's edge", btn, c)
                            )
                        elif btn["cut"]:
                            bad.append((where, btn["name"], "its words cut"))
                    # Buttons on one row never lie over each other.
                    bs = got["buttons"]
                    for i, x in enumerate(bs):
                        for y in bs[i + 1 :]:
                            if (
                                x["l"] < y["r"] - 0.5
                                and y["l"] < x["r"] - 0.5
                                and x["t"] < y["b"] - 0.5
                                and y["t"] < x["b"] - 0.5
                            ):
                                bad.append((where, x["name"], "over", y["name"]))
        finally:
            b.close()
    assert seen == len(SIZES) * (2 * 5 + 2 * 3)
    assert not bad, bad
