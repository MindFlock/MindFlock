"""Keys a session row advertises, and the ways between pages (wave 1.21).

F2 right after a click on a session row renamed nothing and typed "OQ" into
the agent: the click hands the keyboard to the row's terminal, and the
terminal sent F2 on as an escape code (judge 3, daily finding 2). The Menu
key pasted the clipboard into the agent the same way. Now the terminal gives
both back to the row while a row is the last thing clicked; a click INTO the
terminal makes F2 the agent's again.

Runs first in the package, before anything else changes the fleet: it renames
nothing (the edit is left with Escape) and clears what it typed (Ctrl+U).
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: A finished session no other round-8 test answers, ships or types into.
QUIET = "csv-export"
#: xterm's escape code for F2.
F2_SEQ = "\x1bOQ"


def _sent_frames(page) -> list:
    """Every text frame the page sends on any socket, from now on."""
    sent: list = []

    def on_ws(ws):
        ws.on(
            "framesent",
            lambda payload: sent.append(payload if isinstance(payload, str) else ""),
        )

    page.on("websocket", on_ws)
    return sent


def _typed(frame: str) -> bool:
    """Whether a frame is a key or a paste for the agent: plain text, a
    bracketed paste, or Shift+F10's escape code; not a JSON control message
    nor the terminal's answer to a query."""
    if not frame or frame.startswith("{"):
        return False
    if frame.startswith(("\x1b[?", "\x1b[>", "\x1b]")):
        return "\x1b[200~" in frame
    return True


def _keyboard_in_terminal(page) -> bool:
    return page.evaluate(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))"
    )


def _row(page, title: str):
    return page.locator("li.inst[data-title='%s']" % title)


def _click_row(page, title: str) -> None:
    row = _row(page, title)
    expect(row).to_be_visible(timeout=15_000)
    row.scroll_into_view_if_needed()
    row.locator(".inst-row .meta").first.click()
    page.wait_for_function(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))",
        timeout=10_000,
    )


def test_f2_after_a_click_on_a_row_renames_it_and_types_nothing(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    _click_row(page, QUIET)
    page.wait_for_timeout(300)
    page.keyboard.press("F2")
    edit = _row(page, QUIET).locator("input.title-edit")
    expect(edit).to_be_visible(timeout=5_000)
    expect(edit).to_be_focused()
    assert not any(F2_SEQ in f for f in sent), "F2 reached the agent"
    # Escape leaves the name as it was and gives the keyboard back to the
    # terminal, where it was before F2.
    page.keyboard.press("Escape")
    expect(edit).to_have_count(0)
    page.wait_for_function(
        "() => !!(document.activeElement && document.activeElement.closest('.xterm'))",
        timeout=5_000,
    )
    # Typing still reaches the agent after all that (that is what the click
    # is for): one letter goes out, then Ctrl+U clears the stub's prompt.
    before = len(sent)
    page.keyboard.type("q")
    page.wait_for_timeout(400)
    assert any("q" in f for f in sent[before:]), sent[before:]
    page.keyboard.press("Control+u")


def test_the_menu_key_after_a_click_on_a_row_opens_its_menu(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    for key in ("ContextMenu", "Shift+F10"):
        _click_row(page, QUIET)
        before = len(sent)
        page.keyboard.press(key)
        menu = page.locator("[role=menu]").first
        expect(menu).to_be_visible(timeout=5_000)
        page.wait_for_timeout(300)
        # Nothing was pasted or typed into the agent (the terminal's own
        # replies to its attach, ESC [ ? / ESC [ > / ESC ], are not keys).
        assert not [f for f in sent[before:] if _typed(f)], (key, sent[before:])
        page.keyboard.press("Escape")
        expect(menu).to_have_count(0)


def test_f2_in_a_terminal_clicked_into_is_the_agents(fleet, surface):
    page = surface("desk", "")
    sent = _sent_frames(page)
    _click_row(page, QUIET)
    pane = page.locator("section.pane[data-title='%s'] .xterm" % QUIET).first
    expect(pane).to_be_visible(timeout=10_000)
    pane.click()
    assert _keyboard_in_terminal(page)
    page.keyboard.press("F2")
    page.wait_for_timeout(400)
    expect(_row(page, QUIET).locator("input.title-edit")).to_have_count(0)
    assert any(F2_SEQ in f for f in sent), "the terminal did not get its F2"
    page.keyboard.press("Control+u")
