"""The keyboard and screen-reader walks of T-123, on the v1-fleet preview.

Each walk is a job a person does with keys only (SPEC §15), held to SPEC
§15.1: focus is always visible and never falls to the page body, Tab follows
the eye, every dialog and popover gives focus back to what opened it, every
control has a name, the Needs you count is announced once and in words, the
layout holds at 200 % zoom and at 320 px, and Reduce motion stops all
movement. The audit they back is ``docs/qa/1.0-a11y.md``.

The walks read state, except the two that change the fleet (a session closed
and reopened; one card answered), which run last in this file.
"""

from __future__ import annotations

import re

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

#: The focused element, as a person and a screen reader meet it.
FOCUS = r"""() => {
  const a = document.activeElement;
  if (!a || a === document.body || a === document.documentElement || !a.isConnected) return null;
  const cs = getComputedStyle(a);
  const ring = (parseFloat(cs.outlineWidth) >= 2 && cs.outlineStyle !== 'none')
    || (cs.boxShadow && cs.boxShadow !== 'none');
  return {
    tag: a.tagName.toLowerCase(), id: a.id, cls: typeof a.className === 'string' ? a.className : '',
    ring, sidebar: !!a.closest('#sidebar'), main: !!a.closest('main, [role=main]'),
    bottom: !!a.closest('.mf-bottom-bar'), top: !!a.closest('#topbar, .mf-lower-bar'),
    label: (a.getAttribute('aria-label') || a.innerText || '').trim().slice(0, 60),
  };
}"""


def focused(page):
    return page.evaluate(FOCUS)


def press(page, key, wait=120):
    page.keyboard.press(key)
    page.wait_for_timeout(wait)


def tab_until(page, test, limit=90, key="Tab"):
    """Tab until `test(focused)` holds; the focus it stopped on, or None."""
    for _ in range(limit):
        press(page, key, 40)
        f = focused(page)
        if f and test(f):
            return f
    return None


# ---- focus is never lost -----------------------------------------------------


def test_a_key_that_opens_a_view_puts_focus_in_it(kb):
    """Alt+J from a terminal, then Alt+R: each view takes focus in its main
    area (it used to fall to the body, and Tab began again at the top bar)."""
    page = kb()
    page.click(".xterm-screen", position={"x": 40, "y": 40})
    expect(page.locator(".xterm-helper-textarea").first).to_be_focused()
    press(page, "Alt+j", 600)
    expect(page.locator("#decisions-view")).to_be_focused()
    press(page, "Tab")
    f = focused(page)
    assert f and f["main"], "Tab from Needs you's main went to %r" % f
    press(page, "Alt+r", 600)
    expect(page.locator("main.rp-body")).to_be_focused()
    expect(page.locator("main.rp-body")).to_have_accessible_name("Routes")


def test_popovers_hand_focus_back_to_their_pill(kb):
    """A Tab past a bar popover's last control closes it and focus goes back
    to its pill (it used to fall to the body, the popover left open)."""
    page = kb()
    for pill in ("#notif-btn", ".mf-fleet-item", ".mf-computer-item", ".mf-usage-item"):
        page.focus(pill)
        press(page, "Enter", 600)
        expect(page.locator(".mf-pop")).to_have_count(1)
        for _ in range(16):
            press(page, "Tab", 60)
            if page.locator(".mf-pop").count() == 0:
                break
        expect(page.locator(".mf-pop")).to_have_count(0)
        expect(page.locator(pill)).to_be_focused()


def test_dialogs_keep_tab_inside_and_give_focus_back(kb):
    """The shortcut sheet and New keep Tab inside and, on Esc, give focus back
    to what opened them; a menu does the same on Esc. New is Home's field
    with New session chosen, in Home open large over the grid."""
    page = kb()
    # The shortcut sheet (Ctrl+/).
    page.focus("#new-btn")
    press(page, "Control+/", 500)
    sheet = page.locator(".shortcuts-card")
    expect(sheet).to_have_attribute("aria-modal", "true")
    for _ in range(8):
        press(page, "Tab", 40)
        assert page.evaluate(
            "() => !!document.activeElement.closest('.shortcuts-card')"
        ), "Tab left the shortcut sheet"
    press(page, "Escape", 400)
    expect(page.locator("#new-btn")).to_be_focused()
    # New (Alt+N): Home's field, focused, with New session chosen; Tab wraps
    # inside Home; a chip's picker is not pulled back.
    press(page, "Alt+n", 800)
    field = page.locator(".home-over .home-input")
    expect(field).to_be_focused(timeout=5000)
    expect(page.locator(".home-mode[aria-checked=true]")).to_have_text("New session")
    page.keyboard.type("fix the header spacing")
    chip = page.locator('.home-over button.home-plan-chip[title="Agent"]').first
    expect(chip).to_be_visible(timeout=10_000)
    for _ in range(20):
        press(page, "Tab", 40)
        assert page.evaluate(
            "() => !!document.activeElement.closest('.home-over')"
        ), "Tab left New"
    chip.focus()
    press(page, "Enter", 500)
    press(page, "ArrowDown", 200)
    assert page.evaluate(
        "() => document.activeElement.getAttribute('role')"
    ).startswith("menuitem")
    press(page, "Escape", 300)
    expect(chip).to_be_focused()
    press(page, "Escape", 600)
    expect(page.locator(".home-over")).to_have_count(0)
    expect(page.locator("#new-btn")).to_be_focused()
    # A session's menu.
    kebab = page.locator("li.inst .row-kebab").first
    kebab.focus()
    press(page, "Enter", 400)
    expect(page.locator("[role=menu]")).to_have_count(1)
    press(page, "ArrowDown")
    press(page, "Escape", 300)
    expect(kebab).to_be_focused()


def test_a_dialog_opened_from_a_menu_gives_focus_back_to_the_menus_button(kb):
    """More › Prompts and More › Recently closed open a dialog from a menu
    row; on Esc focus goes back to ⋯ More, not to the grid (the row that
    opened the dialog left the page with its menu; ui/focusBack.ts)."""
    page = kb()
    for letter, dialog in (("p", "Prompts"), ("r", "Recently closed")):
        page.focus("#more-btn")
        press(page, "Enter", 400)
        expect(page.locator("#more-menu")).to_have_count(1)
        press(page, letter, 150)
        assert page.evaluate(
            "() => (document.activeElement.getAttribute('aria-label') || '')"
        ).startswith(dialog)
        press(page, "Enter", 700)
        expect(page.locator("#more-menu")).to_have_count(0)
        expect(page.locator("[aria-modal=true]").first).to_be_visible()
        press(page, "Escape", 600)
        expect(page.locator("[aria-modal=true]")).to_have_count(0)
        expect(page.locator("#more-btn")).to_be_focused()


# ---- order, rings and names ----------------------------------------------------


def test_tab_follows_the_eye_and_every_stop_shows_a_ring_and_a_name(kb):
    """From the top: the two top bars, the sidebar, the main area, the bottom
    bar last. Every stop draws the 2 px ring and has a name."""
    page = kb()
    order, bad = [], []
    for _ in range(90):
        press(page, "Tab", 30)
        f = focused(page)
        if not f:
            bad.append("focus on the body")
            continue
        where = (
            "top"
            if f["top"]
            else (
                "sidebar"
                if f["sidebar"]
                else "bottom" if f["bottom"] else "main" if f["main"] else "other"
            )
        )
        if not order or order[-1] != where:
            order.append(where)
        if f["cls"].find("xterm-helper-textarea") >= 0:
            break  # into a terminal: Tab is the agent's from here
        if not f["ring"]:
            bad.append(
                "no ring: %s#%s.%s %r" % (f["tag"], f["id"], f["cls"][:40], f["label"])
            )
        if not f["label"]:
            name = page.evaluate(
                "() => document.activeElement.getAttribute('aria-labelledby')"
            )
            if not name:
                bad.append("no name: %s#%s.%s" % (f["tag"], f["id"], f["cls"][:40]))
    assert order[:2] == ["top", "sidebar"], "Tab order: %s" % order
    assert "bottom" not in order[: order.index("sidebar") + 1], (
        "the bottom bar came before the sidebar: %s" % order
    )
    assert not bad, "\n".join(bad[:12])


def test_settings_search_takes_focus_with_its_ring(kb):
    """Ctrl+, lands on Settings' search, which draws the 2 px ring (its own
    sheet had swapped it for a 1 px border, like some forty fields)."""
    page = kb()
    press(page, "Control+,", 900)
    expect(page.locator("#settings-search")).to_be_focused()
    assert focused(page)["ring"], "the settings search shows no 2 px ring"


def test_settings_controls_have_names(kb):
    """The search points at its list only while there is one; two checkboxes
    have names; a picker says its value (first: the words on it, then its
    row)."""
    page = kb("#settings/general", view="")
    page.wait_for_timeout(1000)
    search = page.locator("#settings-search")
    assert search.get_attribute("aria-controls") is None
    search.focus()
    page.keyboard.type("voice")
    expect(search).to_have_attribute("aria-controls", "settings-search-results")
    expect(page.locator("#settings-search-results")).to_have_count(1)
    page.goto(page.url.split("#")[0] + "#settings/voice")
    page.wait_for_timeout(1200)
    # Its voice is a ui/Picker now (one kind of drop-down): its value, then
    # its row's label.
    expect(
        page.locator('[data-field="assistant_voice"] button.ui-picker')
    ).to_have_accessible_name(re.compile(r"^.+ Its voice$"))
    # Its value first, the words on it, then its row (label in name).
    picker = page.locator('[data-field="stt_backend"] button.ui-picker')
    expect(picker).to_have_accessible_name(re.compile(r"^.+ Recognition$"))
    page.goto(page.url.split("#")[0] + "#settings/projects-git")
    page.wait_for_timeout(1200)
    expect(page.locator("#cursor-auto")).to_have_accessible_name("IDE auto-adopt")
    expect(page.locator("#ide-ticket")).to_have_accessible_name(
        "Open IDE when a ticket starts"
    )


# ---- what is announced --------------------------------------------------------


def test_the_needs_you_count_is_one_polite_region_in_words(kb):
    """One polite live region carries the count, in words; the tab's number
    and the page's pill are not live regions too (it was read twice, as a
    bare number)."""
    page = kb("#needs-you", view="decisions")
    live = page.locator('[aria-live]:not([aria-live="off"])').filter(
        has_text=re.compile(r"\d+ need")
    )
    expect(live).to_have_count(1)
    expect(live).to_have_text(re.compile(r"^\d+ needs? you$"))
    expect(live).to_have_attribute("aria-live", "polite")
    assert page.locator(".lb-n[aria-live], #dc-count[aria-live]").count() == 0


# ---- zoom and width -------------------------------------------------------------


OVERLAPS = r"""(sel) => {
  const bs = [...document.querySelectorAll(sel)].filter(b => { const r = b.getBoundingClientRect(); return r.width > 0 && getComputedStyle(b).visibility !== 'hidden'; });
  const out = [];
  for (const b of bs) { const r = b.getBoundingClientRect(); if (r.right > innerWidth + 1 || r.left < -1) out.push('off the edge: ' + (b.className || b.id)); }
  for (let i = 0; i < bs.length; i++) for (let j = i + 1; j < bs.length; j++) {
    const a = bs[i].getBoundingClientRect(), c = bs[j].getBoundingClientRect();
    if (a.left < c.right - 2 && c.left < a.right - 2 && a.top < c.bottom - 2 && c.top < a.bottom - 2) out.push('overlap: ' + bs[i].className + ' x ' + bs[j].className);
  }
  return out;
}"""


def test_the_bottom_bar_holds_at_320_px(kb):
    page = kb("", w=320, h=640)
    page.wait_for_timeout(800)
    bad = page.evaluate(OVERLAPS, ".mf-bottom-bar .mf-bar-btn")
    assert not bad, bad


def test_saved_routes_stack_at_200_percent(kb):
    """1280 x 800 at 200 % is a 640 x 400 window: the list, the editor and its
    about column stack, none squeezed to a word a line."""
    page = kb("#routes", view="routes", w=640, h=400)
    page.wait_for_timeout(1000)
    widths = page.evaluate(
        "() => [...document.querySelector('.re-saved').children].map(c => Math.round(c.getBoundingClientRect().width))"
    )
    assert widths and min(widths) >= 560, "columns of %s px in a 640 px window" % widths


# ---- motion ----------------------------------------------------------------------


RUNNING = """() => document.getAnimations().filter(a => a.playState === 'running').map(a => {
  const t = a.effect && a.effect.target; const k = a.effect && a.effect.getKeyframes ? Object.keys(a.effect.getKeyframes()[0] || {}).filter(x => !['offset', 'easing', 'composite', 'computedOffset'].includes(x)).join('/') : '';
  return (a.animationName || 'transition') + ':' + k + ' on ' + (t ? t.tagName + '.' + String(t.className && t.className.baseVal !== undefined ? t.className.baseVal : t.className).slice(0, 40) : '?') + ' ' + (a.effect.getTiming().duration) + 'ms x' + a.effect.getTiming().iterations })"""


def moving(page) -> list:
    """What moves: every running animation but a one-off fade (an opacity or
    colour change: the terminal's scrollbar fading out is not motion), and
    but one cut to a single 0.01 ms run, which is exactly what Reduce motion
    makes of a change (base.css): on a slow frame it is caught mid-way, and
    it is over before an eye could see it. A 0.01 ms run that repeats is
    still counted: it flickers."""
    return [
        a
        for a in page.evaluate(RUNNING)
        if not a.endswith(" 0.01ms x1")
        and not re.match(
            r"transition:(opacity|color|background-color|border-color)(/(opacity|color|background-color|border-color))* .* x1$",
            a,
        )
    ]


def test_reduce_motion_stops_the_ring_and_the_flock(kb):
    """Guards a pass (nothing was found moving): with Reduce motion on, the
    Working ring and the Canvas's birds and wires are still."""
    page = kb("", reduce=True)
    page.wait_for_timeout(800)
    assert moving(page) == []
    page = kb("#routes/canvas", view="sky", reduce=True)
    page.wait_for_timeout(2500)
    assert moving(page) == []


# ---- the phone ----------------------------------------------------------------------


def test_the_phone_zooms_and_shows_where_the_keys_are(kb):
    """The phone page lets a person pinch to zoom, and a keyboard (a tablet's,
    switch control) sees the 2 px ring on what it reaches."""
    page = kb(phone=True, w=390, h=844)
    page.wait_for_timeout(1500)
    meta = page.locator('meta[name="viewport"]').get_attribute("content")
    assert "user-scalable=no" not in meta and "maximum-scale=1" not in meta, meta
    press(page, "Tab")
    f = focused(page)
    assert f and f["ring"], "the phone's first stop shows no ring: %r" % f


# ---- walks that change the fleet (last) --------------------------------------------


def test_closing_a_session_by_keyboard_keeps_focus_in_the_sidebar(kb):
    """Close a session with its row's button: focus stays in the sidebar (it
    fell to the body with the row); Ctrl+Shift+T reopens it."""
    page = kb()
    page.focus("#sidebar li.inst .row-kebab >> nth=-1")
    f = tab_until(
        page,
        lambda f: f["sidebar"] and f["label"] == "Session menu for api-docs",
        key="Shift+Tab",
        limit=60,
    )
    assert f, "no session menu for api-docs in the sidebar"
    press(page, "Tab")
    expect(page.locator(":focus")).to_have_accessible_name("Close session")
    press(page, "Enter", 1500)
    f = focused(page)
    assert f and f["sidebar"], "after closing, focus went to %r" % f
    expect(page.locator(".ui-toast", has_text="Closed")).to_have_count(1)
    press(page, "Control+Shift+t", 2000)
    expect(page.locator("#sidebar li.inst", has_text="api-docs")).to_have_count(
        1, timeout=10_000
    )
