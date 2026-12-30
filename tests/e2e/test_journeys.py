"""Journeys: the first ten minutes of MindFlock, as a user sees them.

Each test boots its own sandboxed server (stub agent, scratch home, own tmux)
and drives the real UI in headless Chrome. Assertions are on visible text and
DOM state the way a person would check them — a row with the name, a chip with
a label, a dialog that is there or not — so a UX rough edge cannot come back
silently. See ``conftest.py`` for the fixtures and ``docs/development.md`` →
"Journey tests" for how to run them.
"""

from __future__ import annotations

import json
import re
import time
import urllib.request

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

SESSION_UP_TIMEOUT_MS = 30_000


def _create_session(srv, title: str) -> None:
    """Start a session through the API (the New dialog's own call) and wait
    for it to leave ``loading`` — for journeys that start AFTER creation."""
    req = urllib.request.Request(
        srv.base_url + "/api/instances",
        data=json.dumps({"title": title, "repo_path": str(srv.repo)}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status in (200, 202), r.status
    deadline = time.time() + 30
    while time.time() < deadline:
        row = next((s for s in srv.state() if s.get("title") == title), None)
        if row and row.get("status") not in (None, "", "loading"):
            return
        time.sleep(0.25)
    raise AssertionError("session %r never left loading: %r" % (title, srv.state()))


def _titles(srv) -> list:
    return [s.get("title") for s in srv.state()]


def _wait_listed(srv, title: str, listed: bool, timeout: float = 30.0) -> None:
    """Wait for the server to list ``title`` (or to stop listing it). The
    sidebar moves at the click (the row goes on ✕ and comes back on Reopen
    before the server has answered), so the row is not the server's word."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if (title in _titles(srv)) is listed:
            return
        time.sleep(0.2)
    raise AssertionError(
        "the server %s %r: %r"
        % ("never listed" if listed else "still lists", title, _titles(srv))
    )


# --------------------------------------------------------------------------- #
# first_run
# --------------------------------------------------------------------------- #
@pytest.mark.mf_server(onboarded=False, stub_agent=False)
def test_first_run(mf_server, page, open_app):
    """A fresh machine (never onboarded, no agent CLI) opens on the first-run
    card (Agent · Project · First task) with nothing stacked on it; Esc skips
    setup and lands on the empty Terminals view with the Finish setting up
    chip, whose list's agent row opens the checklist that lists the doctor
    items, offers to install what is missing, and offers a New session."""
    open_app(mf_server)

    first = page.locator(".fr-card")
    expect(first).to_be_visible(timeout=15_000)
    expect(first.locator(".fr-stepper")).to_contain_text("Agent")
    expect(first.locator(".fr-stepper")).to_contain_text("Project")
    expect(first.locator(".fr-stepper")).to_contain_text("First task")
    expect(first).to_contain_text("Welcome to your flock")
    # The real flock flies behind the card (T-085).
    expect(page.locator(".fr-layer canvas.fr-flock")).to_have_count(1)
    # The card replaces the Setup modal and the welcome card on a first run:
    # neither opens under or over it.
    # (a ui/Dialog is a .ui-dlg-layer; .modal is the old frame.)
    modals = page.locator(".modal, .ui-dlg-layer")
    assert modals.count() == 0, [
        modals.nth(i).get_attribute("id") for i in range(modals.count())
    ]

    # Skip setup (Esc): the empty Terminals view and the chip, for good.
    page.keyboard.press("Escape")
    expect(first).to_have_count(0)
    expect(page.locator("#empty[data-mode='plain']")).to_be_visible()
    # Skipping starts no session, so nothing opens by itself: no welcome card
    # in the corner and no tour (SPEC §10.3).
    expect(page.locator("#welcome-corner")).to_have_count(0)
    expect(page.locator(".coach-layer")).to_have_count(0)
    chip = page.locator("#setup-chip")
    expect(chip).to_contain_text(re.compile(r"Setup\s*·\s*\d"), timeout=10_000)
    page.reload()
    expect(chip).to_contain_text(re.compile(r"Setup\s*·\s*\d"), timeout=15_000)
    expect(page.locator(".fr-card")).to_have_count(0)
    # The chip opens Finish setting up (SPEC §10.2); after Skip setup its
    # first row is the agent, which opens the Setup checklist.
    chip.click()
    agent_row = page.locator('#finish-setup-list .fs-row[data-item="agent"]')
    expect(agent_row).to_be_visible()
    agent_row.click()
    card = page.locator("#setup-dialog")
    expect(card).to_be_visible()

    # The install button names what is missing (the agent CLI here). Round 5:
    # the row it fixes is not repeated above it — the button IS the row.
    install = card.locator("#doctor-install-btn")
    expect(install).to_be_visible(timeout=30_000)
    expect(install).to_contain_text("Install")
    # Every check that blocks getting started, tmux included, is one click
    # away under "All checks" — never the phone / tailnet extras.
    card.locator(".setup-allchecks > summary").first.click()
    items = card.locator(".setup-allchecks ul.doctor-list li.doctor-check")
    expect(items.first).to_be_visible()
    labels = [t.strip() for t in items.locator(".doctor-label").all_inner_texts()]
    assert labels and all(labels), labels
    assert any("tmux" in t for t in labels), labels
    assert any("agent" in t.lower() or "claude" in t.lower() for t in labels), labels
    assert not any(
        "tailscale" in t.lower() or "mtu" in t.lower() for t in labels
    ), labels

    # ...and the way forward.
    new_btn = card.locator("button.setup-new")
    expect(new_btn).to_be_visible()
    expect(new_btn).to_contain_text("New session")
    # `general.onboarded` is derived from the setup checklist now; a fresh
    # store may omit it entirely. Never true before the first session.
    assert mf_server.settings().get("general", {}).get("onboarded") is not True


# --------------------------------------------------------------------------- #
# new_session
# --------------------------------------------------------------------------- #
def test_new_session(mf_server, page, open_app):
    """Ctrl+N → name it → Create: a sidebar row with the name appears, its
    pane shows a terminal, and the row's state chip has a label."""
    title = "journey-alpha"
    open_app(mf_server)

    # Ctrl+N is Home's field with New session chosen: the words, a card per
    # line (project, computer, name, agent, route) and Start. The full form
    # is one click away, under Options › All of New's choices….
    page.keyboard.press("Control+n")
    field = page.locator(".home-input")
    expect(field).to_be_visible(timeout=10_000)
    expect(page.locator(".home-mode[aria-checked=true]")).to_have_text("New session")
    field.fill("say hello")
    expect(page.locator(".home-plan").first).to_be_visible(timeout=10_000)
    expect(
        page.locator('.home-plan button.home-plan-chip[title="Route"]').first
    ).to_be_visible()
    page.locator(".home-field-foot").get_by_role("button", name="Options").click()
    page.get_by_role("menuitem", name=re.compile("All of New's choices")).click()
    dialog = page.locator("#new-dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog).to_contain_text("New")
    # The words came along as its task.
    expect(dialog.locator("#new-prompt")).to_have_value("say hello")
    folder = dialog.locator("#new-repo-path")
    expect(folder).to_be_visible(timeout=10_000)
    folder.fill(str(mf_server.repo))
    # The name is optional (a blank one is named from the task), so it sits
    # in the form's fold ("Name, model, templates and more"): open it the way
    # a user would to pick one.
    advanced = dialog.locator("details#new-advanced")
    if advanced.get_attribute("open") is None:
        advanced.locator("summary").first.click()
    name = dialog.locator("#new-title")
    expect(name).to_be_visible(timeout=10_000)
    name.fill(title)
    # The Agent field is a ui/Picker (a button): its value is the words it shows.
    expect(dialog.locator("#new-program .ui-picker-value")).to_have_text(
        re.compile(r"^claude( \(not installed\))?$")
    )

    create = dialog.locator("#new-form button[type='submit']")
    expect(create).to_contain_text("Start")  # round 5: one verb, Start
    create.click()
    expect(dialog).to_have_count(0, timeout=SESSION_UP_TIMEOUT_MS)

    row = page.locator("li.inst[data-title='%s']" % title)
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(row.locator("span.title")).to_contain_text(title)

    pane = page.locator("section.pane[data-title='%s']" % title)
    expect(pane).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(pane.locator(".term-container .xterm").first).to_be_visible(
        timeout=SESSION_UP_TIMEOUT_MS
    )

    # 1.0 sidebar row: the state is an icon, and its words are the icon
    # button's name (also its tooltip), not a chip on the row.
    status = row.locator("button.row-status").first
    expect(status).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(status.locator("svg").first).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(status).to_have_attribute(
        "aria-label", re.compile(r"\S"), timeout=SESSION_UP_TIMEOUT_MS
    )
    assert (status.get_attribute("aria-label") or "").strip(), "state icon has no name"

    assert title in _titles(mf_server)
    assert mf_server.settings().get("general", {}).get("onboarded") is True


# --------------------------------------------------------------------------- #
# close_and_reopen
# --------------------------------------------------------------------------- #
def test_close_and_reopen(mf_server, page, open_app):
    """✕ on the row ends the session: the row goes, Recently closed lists it,
    and Reopen brings it back under the same name."""
    title = "journey-close"
    _create_session(mf_server, title)
    open_app(mf_server)

    row = page.locator("li.inst[data-title='%s']" % title)
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    row.hover()
    row.locator("button.kill").click()
    expect(row).to_have_count(0, timeout=SESSION_UP_TIMEOUT_MS)
    _wait_listed(mf_server, title, False)

    recent_btn = page.locator("#recent-btn")
    expect(recent_btn).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    # 1.0 footer: a button named "Recently closed" with its count, showing
    # its word and count ("Closed 1"), not only an icon (first-time judge,
    # finding 2).
    expect(recent_btn).to_have_attribute(
        "aria-label", re.compile(r"^Recently closed: \d+ sessions?$")
    )
    expect(recent_btn).to_contain_text("Closed")
    recent_btn.click()

    dialog = page.locator("#recent-dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog).to_contain_text("Recently closed")
    entry = dialog.locator(".recent-row", has_text=title)
    expect(entry.first).to_be_visible(timeout=15_000)
    entry.first.locator("button.recent-reopen").click()

    expect(dialog).to_have_count(0, timeout=SESSION_UP_TIMEOUT_MS)
    row = page.locator("li.inst[data-title='%s']" % title)
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    expect(row.locator("span.title")).to_contain_text(title)
    _wait_listed(mf_server, title, True)
    expect(row).to_be_visible()  # and the row it showed at the click stayed


# --------------------------------------------------------------------------- #
# connections
# --------------------------------------------------------------------------- #
def test_connections(mf_server, page, open_app):
    """Settings › Health › What MindFlock talks to (the Connections screen):
    every row names a service and shows a status word. The words are read
    from the DOM and only asserted non-empty, so a rename of the labels does
    not break this. Settings is a page (SPEC §9.1); Health is its section."""
    open_app(mf_server)

    page.locator("#settings-btn").click()
    settings = page.locator("#settings-page")
    expect(settings).to_be_visible(timeout=10_000)
    # Connections is its own page in the Work group (newcomer judge 5,
    # finding 7: nobody looked for Connect GitHub under Health).
    settings.locator(".set-nav-item[data-section='connections']").click()
    expect(page).to_have_url(re.compile(r"#settings/connections$"))
    screen = settings.locator(".set-screen[data-screen='connections']")
    expect(screen).to_be_visible()

    rows = screen.locator(".conn-row")
    expect(rows.first).to_be_visible(timeout=45_000)
    # Rows past the everyday ones sit in the card's closed More options fold
    # (other agents, devices, databases…; ui/Card, T-067), and a hidden row's
    # inner_text is "": open it so every row is checked.
    closed = screen.locator("button.ui-card-more[aria-expanded='false']")
    for _ in range(closed.count()):
        closed.first.click()
    expect(closed).to_have_count(0)
    n = rows.count()
    assert n >= 1
    seen = []
    for i in range(n):
        r = rows.nth(i)
        name = r.locator(".conn-name").inner_text().strip()
        status = r.locator(".conn-pill").inner_text().strip()
        seen.append((name, status))
        assert name, "connection row %d has no name" % i
        assert status, "connection %r has no status word" % name
    # The agent rows: "Agent · Claude Code" (the server's own name still reads
    # "Coding agent · …" on older builds).
    assert any(name.lower().startswith(("agent ·", "coding")) for name, _ in seen), seen


# The Ctrl+W / Delete guard (frontend/src/lib/keymap.ts endShortcutAllowed)
# refuses while ANY dialog or overlay is open, the palette included.
def test_shortcuts_guard(mf_server, page, open_app):
    """With the command palette open, Ctrl+W must not end the focused session."""
    title = "journey-guard"
    _create_session(mf_server, title)
    open_app(mf_server)

    row = page.locator("li.inst[data-title='%s']" % title)
    expect(row).to_be_visible(timeout=SESSION_UP_TIMEOUT_MS)
    row.locator(".inst-row").click()
    expect(row).to_have_class(__import__("re").compile(r"\bactive\b"), timeout=10_000)

    page.keyboard.press("Control+p")
    palette = page.locator("#palette")
    expect(palette).to_be_visible(timeout=10_000)
    expect(palette.locator("#palette-input")).to_be_focused()

    page.keyboard.press("Control+w")
    page.wait_for_timeout(2_000)

    expect(row).to_be_visible()
    assert title in _titles(mf_server), "Ctrl+W closed the session behind the palette"


# --------------------------------------------------------------------------- #
# intake: add a repository once, edit it where it shows
# --------------------------------------------------------------------------- #
def _wait_settings(srv, pred, timeout: float = 10.0):
    """The settings file once ``pred`` holds (a save is one round trip)."""
    deadline = time.time() + timeout
    st = srv.settings()
    while not pred(st) and time.time() < deadline:
        time.sleep(0.2)
        st = srv.settings()
    return st


def test_intake_add_a_repository_once_and_edit_it_where_it_shows(
    mf_server, page, open_app
):
    """Intake → GitHub PRs with nothing watched: the add flow leads. One slug,
    two uses ticked, "Finish with defaults" → ONE save puts it on the PR list
    (switched OFF — a never-chosen setup) and Verify's list; its heading shows
    even though GitHub can't be listed here, and its Edit → Remove (arm, then
    confirm) takes it off the PR list only."""
    repo = "acme/widgets"
    open_app(mf_server)

    page.locator("#intake-btn").click()
    panel = page.locator("#intake-panel")
    expect(panel).to_be_visible(timeout=10_000)
    page.locator("#intake-tab-prs").click()

    # Round 5: an empty PRs tab shows one setup card (Connect GitHub → Pick a
    # repo → Turn on); the add flow opens from its "Pick a repo…", never by itself.
    expect(panel.locator("#ik-add-flow")).to_have_count(0)
    panel.get_by_role("button", name="Pick a repo…").click()
    flow = panel.locator("#ik-add-flow")
    expect(flow).to_be_visible(timeout=10_000)
    expect(flow.locator(".ik-kind[data-kind='repo']")).to_have_attribute(
        "aria-checked", "true"
    )
    flow.locator("#ik-add-repo").fill(repo)
    pr_tick = flow.locator(".ik-use[data-use='pr'] input")
    expect(pr_tick).to_be_checked()
    flow.locator(".ik-use[data-use='verify'] input").check()
    flow.get_by_role("button", name="Finish with defaults").click()
    expect(flow).to_have_count(0, timeout=10_000)

    st = _wait_settings(
        mf_server,
        lambda s: s.get("repository", {}).get("verify_repos") == [repo],
    )
    assert st.get("github", {}).get("repos") == [repo], st.get("github")
    assert st.get("github", {}).get("enabled") is False, st.get("github")
    assert st.get("repository", {}).get("verify_repos") == [repo], st.get("repository")

    head = panel.locator(".ik-source-group[data-group-key='%s']" % repo)
    expect(head).to_be_visible(timeout=10_000)
    head.locator(".ik-head-action").click()
    editor = head.locator(".ik-editor")
    expect(editor).to_be_visible(timeout=5_000)
    expect(editor.locator(".ik-use[data-use='verify'] input")).to_be_checked()
    remove = editor.locator("button.ik-arm")
    remove.click()
    expect(remove).to_contain_text("Confirm")
    remove.click()
    expect(head).to_have_count(0, timeout=10_000)

    # An empty list is the default, so the store may omit the key entirely.
    st = _wait_settings(mf_server, lambda s: not s.get("github", {}).get("repos"))
    assert not st.get("github", {}).get("repos"), st.get("github")
    # Verify keeps watching it: Remove took it off THIS list only.
    assert st.get("repository", {}).get("verify_repos") == [repo], st.get("repository")


# --------------------------------------------------------------------------- #
# intake: adding a ticket source never picks the tracker for you
# --------------------------------------------------------------------------- #
def test_intake_add_a_ticket_source_makes_you_pick_the_tracker(
    mf_server, page, open_app
):
    """Intake → Tickets with no source: the add flow leads with NO tile picked
    and Continue disabled, titled "Add a source" — not the first tracker's name
    (v0.8.6 opened a card titled GitHub Issues over a select set to it). A
    tile only marks the choice; Continue drafts it, and only then does the
    title name it. Cancel leaves nothing saved."""
    open_app(mf_server)

    page.locator("#intake-btn").click()
    panel = page.locator("#intake-panel")
    expect(panel).to_be_visible(timeout=10_000)

    flow = panel.locator("#ik-add-flow")
    expect(flow).to_be_visible(timeout=10_000)
    title = flow.locator(".ik-add-title")
    expect(title).to_have_text("Add a source")
    expect(flow.locator(".ik-kind[aria-checked='true']")).to_have_count(0)
    # GitHub issues live in their own tab (a repository with New issues), so
    # the tracker list has no look-alike GitHub Issues tile.
    expect(flow.locator(".ik-kind[data-kind='github_issues']")).to_have_count(0)
    expect(flow.locator(".ik-kind[data-kind='repo']")).to_contain_text("in a repo")
    cont = flow.locator("#ik-add-continue")
    expect(cont).to_be_disabled()
    expect(flow.locator("#ik-add-pick-hint")).to_contain_text("Pick your tracker")

    # A tile marks the choice — nothing is drafted, the title still names nothing.
    flow.locator(".ik-kind[data-kind='jira']").click()
    expect(flow.locator(".ik-kind[data-kind='jira']")).to_have_attribute(
        "aria-checked", "true"
    )
    expect(title).to_have_text("Add a source")
    expect(flow.locator(".tk-source-editor")).to_have_count(0)
    expect(cont).to_be_enabled()

    cont.click()
    expect(title).to_have_text("Add Jira")
    expect(flow.locator(".tk-source-editor[data-section='connect']")).to_be_visible()

    flow.locator("#ik-add-cancel").click()
    expect(flow).to_have_count(0, timeout=10_000)
    sources = mf_server.api("/api/settings/ticketing/sources").get("sources")
    assert not sources, sources
