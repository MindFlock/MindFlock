"""Delete says where the folder goes, and it is there (lead, update 7).

Since Left over (backend core/holding), a Delete moves the session's folder
whole to Left over, uncommitted changes and all, and Put back there returns
it; only the session itself can't come back. The journey at a desk width
and at 390 px: the question says so (no "can't be undone" about the
folder), the toast names where the folder went and its button opens Left
over, and Put back there puts the folder back on disk with the work in it.
"""

from __future__ import annotations

import os

import pytest

from tests.e2e.test_journeys import SESSION_UP_TIMEOUT_MS, _create_session, _wait_listed

expect = pytest.importorskip("playwright.sync_api").expect

TITLE = "search-index"
#: A file the agent never committed: it must come back with the folder.
LOOSE = "notes-in-progress.txt"


def _folder(srv, title: str) -> str:
    row = next(s for s in srv.state() if s.get("title") == title)
    # `folder`: where the agent works (its worktree); `path` is the repo.
    path = row.get("folder") or ""
    assert path and os.path.isdir(path) and path != row.get("path"), row
    return path


@pytest.mark.parametrize("width", [1440, 390])
def test_delete_moves_the_folder_to_left_over_and_put_back_returns_it(
    mf_server, page, open_app, width
):
    _create_session(mf_server, TITLE)
    folder = _folder(mf_server, TITLE)
    with open(os.path.join(folder, LOOSE), "w") as f:
        f.write("half a thought\n")
    page.set_viewport_size({"width": width, "height": 844})
    open_app(mf_server)

    # The row's menu (at 390 the sidebar is a drawer: its button opens it).
    row = page.locator("li.inst[data-title='%s']" % TITLE)
    if not row.is_visible():
        page.locator("#sidebar-toggle, [aria-label='Show sessions']").first.click()
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    row.hover()
    row.get_by_role("button", name="Session menu for " + TITLE).click()
    page.get_by_role("menuitem", name="Delete").first.click()

    # The question: the folder moves, Put back returns it; only the session
    # itself can't come back.
    ask = page.locator(".ui-confirm").last
    expect(ask).to_contain_text(
        "Ends the session and moves its folder to Left over, uncommitted "
        "changes and all; Put back there returns it.",
        timeout=10_000,
    )
    expect(ask).to_contain_text(
        "The session itself can't be brought back: use Close to keep it."
    )
    expect(ask).not_to_contain_text("This can't be undone")
    expect(ask).not_to_contain_text("Deletes the folder")
    ask.get_by_role("button", name="Delete session").click()

    # The toast says where the folder went; its button opens Left over.
    said = page.locator(".ui-toasts .ui-toast").filter(has_text="Deleted " + TITLE)
    expect(said.first).to_contain_text(
        "Deleted %s: its folder is in Left over" % TITLE, timeout=10_000
    )
    _wait_listed(mf_server, TITLE, False)
    said.first.get_by_role("button", name="Open Left over").click()

    # Left over lists it, put away; Put back returns it with the loose file.
    held = page.locator("#tidy-held .tidy-row", has_text=TITLE)
    expect(held.first).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    assert not os.path.exists(folder), "the folder did not move: %s" % folder
    held.first.locator("button.tidy-put-back").click()
    expect(page.locator("#tidy-result").first).to_contain_text(
        TITLE + " is back", timeout=SESSION_UP_TIMEOUT_MS
    )
    assert os.path.isfile(os.path.join(folder, LOOSE)), os.listdir(
        os.path.dirname(folder)
    )
