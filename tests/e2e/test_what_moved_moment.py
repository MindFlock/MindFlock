"""When What moved opens by itself (daily judge D7, SPEC §14.4).

The review saw the sheet come up 3 to 7 minutes in, right after Start and
once over the "Couldn't move release-notes" error toast: it was held for the
first minutes of every load. It opens at load now, before the person has
clicked or pressed anything; once they have, it waits for a pause with no
click or key for 30 s and no toast on screen (lib/quietMoment movedMoment).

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


@pytest.mark.mf_server(onboarded=True)
def test_what_moved_opens_at_load(mf_server, page, open_app):
    _updater(page, mf_server)
    open_app(mf_server)
    # At load, nothing touched: it opens, not minutes in.
    _sheet(page).wait_for(state="visible", timeout=20_000)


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
