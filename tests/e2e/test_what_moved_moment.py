"""When What moved opens by itself (daily judge D7, SPEC §14.4).

The review saw the sheet come up 3 to 7 minutes in, right after Start and
once over the "Couldn't move release-notes" error toast: it was held for the
first minutes of every load. A person who has not seen it for this version
gets it once, at the first quiet moment: the first moment the screen is free
for it, before they have clicked or pressed anything, within 1.5 s of the
app's first screen being drawn (however long a slow computer takes to draw
it: no race with the page's load), or else a pause with no click or key for
30 s and no toast on screen; never popping in seconds later over Home being
read, never while they type in Home's field (lib/quietMoment movedMoment).

Each test boots its own sealed server with a person who updated from 0.24
(the seen version "0.24.0", past the first run, What moved not yet shown).
"""

from __future__ import annotations

import json
import time

import pytest

#: What an updater has in the browser: the 0.x tour seen, no tips.
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false", "mf_whats_new_seen": "0.24.0"}
#: A toast already on screen when the page loads (as the error toast was).
_TOAST = (
    "document.addEventListener('DOMContentLoaded', () => {"
    " const t = document.createElement('div'); t.className = 'ui-toast';"
    " t.id = 'e2e-toast'; t.textContent = \"Couldn't move release-notes\";"
    " document.body.appendChild(t); });"
)


def _updater(page, srv, toast: bool = False):
    r = page.request.post(
        srv.base_url + "/api/prefs", data={"whats_new_seen": "0.24.0"}
    )
    assert r.ok, r.text()
    page.add_init_script(
        "(() => { const kv = %s; for (const k in kv) { try { localStorage.setItem(k, kv[k]); } catch (e) {} } })();"
        % json.dumps(_LOCAL)
    )
    if toast:
        page.add_init_script(_TOAST)


def _sheet(page):
    return page.locator("#what-moved")


#: A key in a text box before the app's first look (the person started
#: typing while the page came up).
_EARLY_KEY = (
    "document.addEventListener('DOMContentLoaded', () => {"
    " const t = document.createElement('textarea'); t.id = 'e2e-early';"
    " document.body.appendChild(t);"
    " t.dispatchEvent(new KeyboardEvent('keydown', {key: 'h', bubbles: true}));"
    " t.remove(); });"
)


@pytest.mark.mf_server(onboarded=True)
def test_what_moved_opens_at_load(mf_server, page, open_app):
    _updater(page, mf_server)
    open_app(mf_server)
    # Nothing touched: it opens once, at the first quiet moment — at load
    # (within AT_LOAD_MS of the first screen, plus the one-second look) or,
    # if what it waits on comes later, at the 30 s pause — never in between,
    # popping in seconds later over the Home being read. Whichever the
    # computer's speed gives, no race.
    page.locator(".home-over textarea.home-input").wait_for(
        state="visible", timeout=20_000
    )
    home_at = time.time()
    _sheet(page).wait_for(state="visible", timeout=45_000)
    gap = time.time() - home_at
    assert gap <= 4 or gap >= 15, (
        "What moved came %.1f s after Home was drawn: over a Home being read" % gap
    )
    # Once: closed, it does not come back on the next load.
    page.locator(".wm-dialog").get_by_role("button", name="Got it").click()
    _sheet(page).wait_for(state="detached", timeout=5_000)
    page.reload()
    page.locator(".home-over textarea.home-input").wait_for(
        state="visible", timeout=20_000
    )
    page.wait_for_timeout(5_000)
    assert _sheet(page).count() == 0, "What moved came back after it was closed"


@pytest.mark.mf_server(onboarded=True)
def test_what_moved_never_opens_while_they_type_in_home(mf_server, page, open_app):
    _updater(page, mf_server)
    page.add_init_script(_EARLY_KEY)
    open_app(mf_server)
    field = page.locator(".home-over textarea.home-input")
    field.wait_for(state="visible", timeout=20_000)
    field.click()
    # Typing in Home's field, a word every couple of seconds: held.
    until = time.time() + 14
    while time.time() < until:
        field.press_sequentially("ab", delay=40)
        page.wait_for_timeout(2_000)
        assert _sheet(page).count() == 0, "What moved opened while they typed"
    # They stop: it comes at the pause, and their words are still there.
    _sheet(page).wait_for(state="visible", timeout=45_000)
    assert field.input_value().startswith("abab")


@pytest.mark.mf_server(onboarded=True)
def test_what_moved_never_covers_a_toast_or_the_work(mf_server, page, open_app):
    _updater(page, mf_server, toast=True)
    open_app(mf_server)
    # A toast on screen: held, however long it stays.
    page.wait_for_timeout(8_000)
    assert _sheet(page).count() == 0, "What moved opened over a toast"
    # The person works (a key every few seconds) and the toast goes.
    page.evaluate("document.getElementById('e2e-toast').remove()")
    until = time.time() + 12
    while time.time() < until:
        page.keyboard.press("Shift")
        page.wait_for_timeout(2_500)
        assert _sheet(page).count() == 0, "What moved opened over the work"
    # The pause: no click or key for 30 s, and it comes.
    _sheet(page).wait_for(state="visible", timeout=45_000)
