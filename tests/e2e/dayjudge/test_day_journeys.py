"""A stranger's whole day on the assembled 1.0: the places it was not easy.

Each test is one fault the whole-day judge hit, written as the journey a
person takes and what they expect at the end. They fail on the build that
was judged (bba5bf5c6) and pass once the fault is gone. The fleet is the
round-8 one (conftest.py): sixteen sessions in acme-api and acme-web, the
stub agent, no model (so Home's router places work by its word scorer).
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

#: A feature by Start right's own rules (core.start_right.size says
#: "feature" for each: a new screen and a setting; two connections).
FEATURE_HELD = (
    "Add a settings screen where people can switch between light and dark "
    "theme, saved per user, in acme-web"
)
FEATURE_NEW = (
    "Build a webhook integration in acme-api so customers get notified when "
    "a receipt is emailed"
)


def _home(page):
    over = page.locator("section.home-over")
    expect(over).to_be_visible(timeout=15_000)
    field = over.locator("textarea.home-input")
    expect(field).to_be_visible(timeout=10_000)
    return over, field


def _entry(fleet, words: str):
    """Home's thread entry whose text starts with ``words`` (newest first)."""
    body = fleet.get("/api/home?limit=50")
    entries = body.get("entries") if isinstance(body, dict) else body
    for e in reversed(list(entries or [])):
        if str(e.get("text") or "").startswith(words[:40]):
            return e
    return None


def _wait_entry(fleet, words: str, pred, timeout: float = 20.0):
    end = time.time() + timeout
    e = None
    while time.time() < end:
        e = _entry(fleet, words)
        if e is not None and pred(e):
            return e
        time.sleep(0.5)
    return e


# --------------------------------------------------------------------------- #
# 2. A feature typed in Home: the offer and the questions
# --------------------------------------------------------------------------- #
def test_a_feature_picked_from_not_sure_where_still_gets_the_offer(fleet, surface):
    """A feature that Home was not sure where to put, once the person picks
    "A new session", is still a feature: its line offers Just start and the
    short interview (docs/web-ui.md "Start right"). On the judged build the
    pick starts it the plain way: no offer, no questions, no notes."""
    page = surface("desk", "#home")
    over, field = _home(page)
    field.fill(FEATURE_HELD)
    field.press("Enter")
    # day-polish (the judge's fault 19) draws the choice's label and its why
    # apart, each once: "A new session" · "in acme-web".
    new = (
        over.locator(".home-leg.is-held button.home-held-row")
        .filter(has=over.page.locator(".home-held-label", has_text="A new session"))
        .filter(has_text="in acme-web")
    )
    expect(new).to_be_visible(timeout=20_000)
    new.click()
    e = _wait_entry(
        fleet,
        FEATURE_HELD,
        lambda e: any(l.get("kind") == "new" for l in e.get("legs") or []),
    )
    assert e is not None, "the send never became a new-session part"
    starts = [l.get("start") for l in e.get("legs") or []]
    assert any(s and s.get("size") == "feature" for s in starts), (
        "a feature picked out of 'Not sure where this goes' lost its size: "
        "legs' start = %r" % starts
    )
    expect(over.get_by_text("This looks like a feature")).to_be_visible(timeout=5_000)


def test_new_session_mode_in_home_sizes_a_feature(fleet, surface):
    """Home's field has three modes; docs/web-ui.md says a start from Home's
    field, Best place or New session, is sized. On the judged build New
    session sends ``via: "new"``, which is not in START_RIGHT_VIA, so a
    feature started that way never gets the offer or the interview."""
    page = surface("desk", "#home")
    over, field = _home(page)
    over.get_by_role("radio", name="New session").click()
    field.fill(FEATURE_NEW)
    field.press("Enter")  # shows what it will start
    start = over.get_by_role("button", name="Start", exact=True)
    expect(start).to_be_visible(timeout=10_000)
    start.click()
    e = _wait_entry(fleet, FEATURE_NEW, lambda e: bool(e.get("legs")))
    assert e is not None, "nothing reached Home's thread"
    starts = [l.get("start") for l in e.get("legs") or []]
    assert any(s and s.get("size") == "feature" for s in starts), (
        "New session in Home's field started a feature without Start right: "
        "via=%r, legs' start = %r" % ((e.get("from") or {}).get("via"), starts)
    )


# --------------------------------------------------------------------------- #
# 3. Sending follow-ups without naming the session
# --------------------------------------------------------------------------- #
def test_a_pasted_picture_is_shown_once(fleet, surface):
    """Pasting a screenshot into Home's field shows it as a chip above the
    field. On the judged build the field's text also gets a code
    (``file:886m``) a person did not type and cannot read: the same picture
    said twice, once as a riddle."""
    page = surface("desk", "#home")
    over, field = _home(page)
    field.fill("")
    page.evaluate("""async () => {
        const c = document.createElement('canvas'); c.width = 40; c.height = 40;
        const x = c.getContext('2d'); x.fillStyle = 'red'; x.fillRect(0, 0, 40, 40);
        const blob = await new Promise(r => c.toBlob(r, 'image/png'));
        const dt = new DataTransfer();
        dt.items.add(new File([blob], 'shot.png', {type: 'image/png'}));
        const ta = document.querySelector('section.home-over textarea.home-input');
        ta.focus();
        ta.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    }""")
    expect(over.get_by_text("shot.png")).to_be_visible(timeout=10_000)
    page.wait_for_timeout(1_000)
    value = field.input_value()
    assert "file:" not in value, "the field's text holds a code: %r" % value
    field.fill("")


# --------------------------------------------------------------------------- #
# 9. Reload and reopen: land where you were, with your words kept
# --------------------------------------------------------------------------- #
def test_a_half_written_new_session_survives_a_reload(fleet, surface):
    """docs/qa/1.0-leaving-and-returning.md: Home's typed words are kept
    (any way out). In New session mode the words come back after a reload,
    but in Best place: the next Enter routes them instead of starting the
    session the person was writing. (In the walk, a reload after Enter had
    shown the Start row once lost the words too; this fleet keeps them, so
    that half is checked here but was not seen failing.)"""
    page = surface("desk", "#home")
    over, field = _home(page)
    over.get_by_role("radio", name="New session").click()
    field.click()
    words = "Add a CSV download button to the usage report"
    page.keyboard.type(words)
    page.wait_for_timeout(800)
    page.reload()
    over, field = _home(page)
    expect(field).to_have_value(words, timeout=10_000)
    mode_kept = over.get_by_role("radio", name="New session").get_attribute(
        "aria-checked"
    )
    # The second way: a reload before Enter, then the start itself. (The
    # judge's version pressed Enter, waited for a Start button and reloaded:
    # a race. Once the plan is on screen Enter starts the session, as the
    # field says, "Enter starts", and the Start row stays drawn after a
    # start, so the words were spent or not by timing alone.)
    page.reload()
    over, field = _home(page)
    after_reload = field.input_value()
    mode_again = over.get_by_role("radio", name="New session").get_attribute(
        "aria-checked"
    )
    assert mode_kept == "true" and mode_again == "true" and after_reload == words, (
        "after a reload: New session mode kept=%r, after a second reload=%r; "
        "words=%r" % (mode_kept, mode_again, after_reload)
    )
    # What will start, for those words, then Enter: it starts.
    expect(over.get_by_label("What starts")).to_contain_text(words, timeout=15_000)
    field.press("Enter")
    e = _wait_entry(fleet, words, lambda e: bool(e.get("legs")))
    assert e is not None and e.get("legs"), (
        "Enter on the kept words started nothing: %r" % e
    )
    expect(field).to_have_value("", timeout=10_000)


def test_a_detail_sent_while_a_feature_waits_can_go_to_that_feature(fleet, surface):
    """A feature typed in Home waits at its short interview (up to two
    minutes). The person adds a detail about the same work meanwhile. The
    owner's rule: never a second session for the same work without asking.
    The waiting part is not a place Home's router knows: in the walk the
    detail became a new session of its own (make-webhook-retry-three-times)
    with its own interview; on another try it was held with search-index,
    billing-export and a new session offered, and not the waiting feature."""
    page = surface("desk", "#home")
    over, field = _home(page)
    first = (
        "Build a Slack integration in acme-web so the team gets a message "
        "when a nightly export finishes"
    )
    field.fill(first)
    field.press("Enter")
    held = over.locator(".home-leg.is-held").get_by_text("A new session in acme-web")
    question = over.get_by_text("Who is it for")
    expect(held.or_(question).first).to_be_visible(timeout=20_000)
    if held.count():
        held.first.click()
    expect(question.first).to_be_visible(timeout=20_000)
    detail = "Also make the Slack message say how long the nightly export took"
    field.fill(detail)
    field.press("Enter")
    e = _wait_entry(
        fleet,
        detail,
        lambda e: any(l.get("kind") or l.get("choices") for l in e.get("legs") or []),
    )
    assert e is not None, "the detail never reached Home's thread"
    waiting = [l.get("session") for l in (_entry(fleet, first) or {}).get("legs") or []]
    waiting = [w for w in waiting if w]
    assert waiting, "the feature has no session name to join"
    legs = e.get("legs") or []
    places = [l.get("session") for l in legs if l.get("kind") != "new"]
    offered = [str(c.get("label") or "") for l in legs for c in l.get("choices") or []]
    joins = any(p in waiting for p in places) or any(
        o.split(" ·")[0] in waiting for o in offered
    )
    assert (
        joins
    ), "the waiting feature %r is no place for its own detail: legs %r, offered %r" % (
        waiting,
        [(l.get("kind"), l.get("session"), l.get("why")) for l in legs],
        offered,
    )


def test_a_session_opened_on_its_diff_is_still_open_after_a_reload(fleet, surface):
    """A person opens theme-toggle from the sidebar, reads its Diff, and
    reloads. The QA table marks "A diff or a file open in a pane … reload:
    the pane keeps its tab" ok, read in code, not walked. Walked: the pane
    is gone from the grid (the four tiles are chosen again) and its Diff
    tab with it."""
    page = surface("desk", "#terminals")
    row = page.locator("li.inst[data-title='theme-toggle']")
    quiet = page.get_by_text(" quiet").locator("visible=true")
    if not row.is_visible() and quiet.count():
        quiet.first.click()
    row.scroll_into_view_if_needed()
    row.click()
    pane = page.locator(
        ".pane", has=page.locator(".pane-title, .title", has_text="theme-toggle")
    ).first
    expect(pane).to_be_visible(timeout=15_000)
    pane.get_by_text("Diff", exact=False).first.click()
    expect(pane.get_by_text("theme.css").first).to_be_visible(timeout=15_000)
    page.reload()
    expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
    pane = page.locator(
        ".pane", has=page.locator(".pane-title, .title", has_text="theme-toggle")
    ).first
    expect(pane).to_be_visible(timeout=15_000)
    expect(pane.get_by_text("theme.css").first).to_be_visible(timeout=15_000)


def test_back_from_a_session_opened_in_home_returns_to_home(fleet, surface):
    """Home → a line's Open → the browser's Back. The person expects Home
    again (where they were). On the judged build the address stays
    ``#terminals`` and Home does not come back."""
    page = surface("desk", "#home")
    over, field = _home(page)
    field.fill("@api-auth run the tests again")
    field.press("Enter")
    leg = over.locator(".home-leg").filter(has_text="api-auth").last
    expect(leg).to_be_visible(timeout=20_000)
    leg.hover()
    leg.get_by_role("button", name="Open").first.click()
    expect(page.locator("section.home-over")).to_have_count(0, timeout=10_000)
    page.go_back()
    expect(page.locator("section.home-over")).to_be_visible(timeout=10_000)


def test_the_phone_reopens_on_the_session_it_was_showing(fleet, surface):
    """On the phone: Sessions → api-auth (its live terminal) → reload (what
    a phone does when it wakes a tab). The person expects api-auth again;
    the judged build always opens the overview (the address is ``/m``
    whatever is on screen)."""
    page = surface("phone")
    page.get_by_text("Sessions", exact=True).locator("visible=true").first.tap()
    page.get_by_text("api-auth", exact=True).locator("visible=true").first.tap()
    expect(page.get_by_role("button", name="Terminal")).to_be_visible(timeout=15_000)
    page.reload()
    page.wait_for_timeout(2_500)
    expect(page.get_by_role("button", name="Terminal")).to_be_visible(timeout=10_000)
    expect(page.get_by_text("api-auth", exact=True).first).to_be_visible()


# --------------------------------------------------------------------------- #
# 8. Sleeping and waking
# --------------------------------------------------------------------------- #
def test_opening_a_sleeping_session_wakes_it_as_the_menu_says(fleet, surface):
    """The row menu's Sleep reads "Stops the agent to free memory. Opening
    it wakes it, same chat" (lib/sessionMenu.ts). Opening it shows "Asleep.
    Wakes on your next message" and it stays asleep: two places, two
    stories (the fleet's agent cap is raised, so no cap holds the wake)."""
    page = surface("desk", "#terminals")
    title = "worker-api"
    row = page.locator("li.inst[data-title='%s']" % title)
    quiet = page.get_by_text(" quiet").locator("visible=true")
    if not row.is_visible() and quiet.count():
        quiet.first.click()
    row.scroll_into_view_if_needed()
    row.click(button="right")
    page.get_by_role("menuitem", name="Sleep").first.click()
    end = time.time() + 15
    while time.time() < end and not (fleet.row(title) or {}).get("sleeping"):
        time.sleep(0.5)
    assert (fleet.row(title) or {}).get("sleeping"), "Sleep did not put it to sleep"
    page.keyboard.press("Escape")
    row.click()
    end = time.time() + 20
    while time.time() < end and (fleet.row(title) or {}).get("sleeping"):
        time.sleep(0.5)
    # The story chosen (day-polish): opened, it is still asleep, and it
    # wakes on your next message; watched for the 20 s above.
    still = bool((fleet.row(title) or {}).get("sleeping"))
    # Woken again as the app wakes it, so the journeys after this one
    # (test_day_polish_journeys puts worker-api to sleep itself) find it
    # awake.
    fleet.post("/api/instances/%s/wake" % title, {})
    end = time.time() + 20
    while time.time() < end and (fleet.row(title) or {}).get("sleeping"):
        time.sleep(0.5)
    assert still, "opened, it woke, though it says it wakes on your next message"
