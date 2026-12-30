"""The round-8 rules (SPEC §5.2, §6, §7.2, §8, §17; the prototype's
``checks/fixture.mjs`` part P19 a–k), checked in the real app.

Each test reads the server's own answer (``/api/decisions``, ``/api/away``,
``/api/unattended/running``, ``/api/instances``) and then what a person sees
at 1280 px (``desk``), in the web app at 390 px (``narrow``) and on the phone
page (``phone``), and holds the two to each other. The tests at the top only
read; the ones at the bottom answer a card or pick a reach, and say so.
"""

from __future__ import annotations

import json
import re
import time

import pytest

from tests.e2e.round8._fleet import settle, wait_for
from tests.e2e.round8.conftest import ARTIFACTS

expect = pytest.importorskip("playwright.sync_api").expect

BANDS = {"blocked", "trouble", "to_check", "yours"}
#: The list's group ids, in the web's words table, for each server band.
GROUP_OF = {
    "blocked": "waiting",
    "trouble": "stopped",
    "to_check": "check",
    "yours": "yours",
}
OUTWARD_LINE = (
    "Plain Y is off on this card because its Yes sends work out of this computer"
)
WORDS_NOT = [
    r"\bRetry\b",
    r"\bRouter\b",
    r"\bRunning routes\b",
    r"\bQueue\b",
    r"\bInbox\b",
    r"Approve & ",
]
#: The words of a Running by itself row's own button (SPEC §7.2).
ROW_STOPS = {"End route", "Pause", "Stop", "Close", "Start again"}
IDEA_STARTS = re.compile(
    r"Ideas? start(s)? (when|by themselves, one)|starts next|in line"
)


def _n(text: str) -> int:
    m = re.search(r"\d+", text or "")
    assert m, "no number in %r" % text
    return int(m.group())


def _title(card: dict) -> str:
    return str((card.get("session") or {}).get("title") or "")


def _hash(page, h: str) -> None:
    page.evaluate("h => { location.hash = h }", h)


def _body(page) -> str:
    return page.evaluate("document.body.innerText")


def _card(page):
    return page.locator("#decisions-view article.dc-card[data-size=full]").first


# --------------------------------------------------------------------------- #
# a) one list, one count
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["desk", "narrow", "phone"])
def test_a_the_groups_add_up_to_the_one_count_everywhere(fleet, surface, kind):
    """P19a: every card is in one of the four groups; the groups add up to
    the one count; the page head, the list, the lower bar's tab and its
    tooltip, the bell and the phone all say that count and those parts."""
    settle(fleet)
    d = fleet.decisions()
    n = d["count"]
    assert n == len(d["cards"]) and n >= 10, d
    assert all(c.get("band") in BANDS for c in d["cards"]), [
        c.get("band") for c in d["cards"]
    ]
    assert sum(d["counts"].values()) == n, d["counts"]
    page = surface(kind, "#needs-you")
    if kind == "phone":
        pill = page.locator("nav#home-loop button.v1-pill[data-pill=needs]")
        expect(pill).to_contain_text("%d need you" % n, timeout=15_000)
        block = page.locator("section.v1-block[aria-label='Needs you']")
        expect(block.locator(".v1-block-count")).to_contain_text("%d need you" % n)
        expect(block.locator(".v1-block-groups")).to_have_text(d["parts"])
        return
    expect(page.locator("#dc-count")).to_have_text(str(n), timeout=15_000)
    expect(page.locator("#dc-parts")).to_have_text(d["parts"])
    expect(page.locator("#todo-btn .lb-n")).to_have_text(str(n))
    if kind == "desk":
        bands = page.locator("nav#dc-queue-col li.dc-q-band")
        expect(bands).to_have_count(sum(1 for v in d["counts"].values() if v))
        got = {
            bands.nth(i).get_attribute("data-band"): _n(
                bands.nth(i).locator(".dc-q-band-n").inner_text()
            )
            for i in range(bands.count())
        }
        want = {GROUP_OF[b]: v for b, v in d["counts"].items() if v}
        assert got == want, (got, want)
        assert sum(got.values()) == n
        expect(page.locator("#dc-queue-count")).to_have_text(str(n))
        # The tab's tooltip is the server's head, word for word.
        page.locator("#todo-btn").hover()
        expect(page.locator(".mf-tip-text").first).to_have_text(
            d["head"], timeout=5_000
        )
        # The bell's first line is the same count.
        page.locator("#notif-btn").click()
        expect(page.locator("#notif-waiting")).to_contain_text("%d need you" % n)


# --------------------------------------------------------------------------- #
# b) a Yes that sends work out has no plain Y
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_b_an_outward_yes_has_no_plain_y(fleet, surface, kind):
    """P19b: a card whose Yes sends work out of this computer draws ⇧Y (or
    "no key" when a check failed), never Y; plain Y on it changes nothing and
    says why. A card that stays here keeps Y."""
    d = fleet.decisions()
    cards = [
        c
        for c in d["cards"]
        if c.get("kind") not in ("choice", "overlap") and _title(c)
    ]
    outward = [c for c in cards if (c.get("yes") or {}).get("outward")]
    # A careful Yes (round 2: a permission to run rm -rf, a deploy) takes no
    # key whether or not it sends work out.
    stays = [
        c
        for c in cards
        if not (c.get("yes") or {}).get("outward")
        and not (c.get("yes") or {}).get("careful")
    ]
    assert len(outward) >= 3 and stays, (
        [_title(c) for c in outward],
        [_title(c) for c in stays],
    )
    if kind == "narrow":
        # At 390 px one of each: a clean outward card, a careful one, one
        # that stays here.
        pick = [next(c for c in outward if not c["yes"].get("careful"))]
        pick += [c for c in outward if c["yes"].get("careful")][:1] + stays[:1]
        cards = pick
    n0 = d["count"]
    presses = {}
    page = surface(kind, "#needs-you")
    expect(page.locator("#dc-count")).to_have_text(str(n0), timeout=15_000)
    for c in cards:
        t = _title(c)
        _hash(page, "#needs-you/" + t)
        card = _card(page)
        expect(card.locator(".dc-session")).to_contain_text(t, timeout=10_000)
        held = bool(
            (c.get("yes") or {}).get("outward") or (c.get("yes") or {}).get("careful")
        )
        block = card.locator("section.ab")
        if c.get("answer") and block.count():
            # A prompt drawn as the answer block (w138): its numbers follow
            # the same rule (round 2) — "1" on a held Yes says why, answers
            # nothing; a plain one keeps its number.
            if held:
                line = block.locator(".ab-line")
                for i in range(4):
                    time.sleep(0.6)
                    page.keyboard.press("1")
                    try:
                        line.wait_for(timeout=1_000)
                        break
                    except Exception:  # noqa: BLE001
                        continue
                presses[t] = i + 1
                expect(line).to_contain_text(
                    (
                        "No key answers this"
                        if c["yes"].get("careful")
                        else "A plain number is off here"
                    ),
                    timeout=2_000,
                )
            continue
        yes = card.locator("button.dc-yes")
        kbd = [k.strip() for k in yes.locator("kbd").all_inner_texts()]
        if (c.get("yes") or {}).get("outward") or (c.get("yes") or {}).get("careful"):
            careful = bool(c["yes"].get("careful"))
            assert "Y" not in kbd, (t, kbd)
            if careful:
                expect(yes.locator(".dc-btn-click")).to_have_text("no key")
                assert kbd == [], (t, kbd)
            else:
                assert kbd == ["⇧Y"], (t, kbd)
            card.focus()
            # A card takes no answer for 500 ms after it shows or changes
            # (askGuard.ts ANSWER_GUARD_MS); a key before that is not taken
            # (the card's buttons dim), so press again until it answers.
            said = card.locator("p.dc-said")
            for i in range(4):
                time.sleep(0.6)
                page.keyboard.press("y")
                try:
                    said.wait_for(timeout=1_000)
                    break
                except Exception:  # noqa: BLE001
                    continue
            presses[t] = i + 1
            expect(said).to_contain_text(
                OUTWARD_LINE if not careful else "No key presses this Yes",
                timeout=2_000,
            )
        else:
            assert kbd == ["Y"], (t, kbd)
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS / ("plain-y-presses-%s.json" % kind)).write_text(json.dumps(presses))
    time.sleep(0.5)
    assert fleet.decisions()["count"] == n0, "plain Y answered an outward card"


# --------------------------------------------------------------------------- #
# c) the check card is the whole review
# --------------------------------------------------------------------------- #
def _diff_files(fleet, title: str) -> list:
    return [
        f["path"] for f in fleet.get("/api/instances/%s/diff/facts" % title)["files"]
    ]


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_c_the_check_card_lists_the_diffs_files_and_its_reach(fleet, surface, kind):
    """P19c: a check card's files are the session's diff; the overlap is said
    once, on the card of a session that shares a file and on no other; a
    failed check turns the button into "Do it anyway" with no key; the button
    is the project's rule and the line under it says whose rule it is."""
    d = fleet.decisions()
    reviews = [c for c in d["cards"] if c.get("kind") == "review"]
    assert len(reviews) >= 5, [_title(c) for c in reviews]
    shared = {s for o in d.get("overlaps") or [] for s in o["sessions"]}
    assert {"theme-toggle", "dark-mode"} <= shared, d.get("overlaps")
    page = surface(kind, "#needs-you")
    for c in reviews:
        t = _title(c)
        _hash(page, "#needs-you/" + t)
        card = _card(page)
        expect(card.locator(".dc-session")).to_contain_text(t, timeout=10_000)
        # The files sit under Details, shut: the paragraph is what decides.
        card.locator("button", has_text="Details").first.click()
        block = card.locator("section.dcr")
        expect(block).to_be_visible()
        files = [
            x.strip()
            for x in block.locator("button.dcr-file code.dcr-path").all_inner_texts()
        ]
        assert files and sorted(files) == sorted(_diff_files(fleet, t)), (t, files)
        overlap = block.locator("p.dcr-overlap")
        if t in shared:
            expect(overlap).to_have_count(1)
            other = ({"theme-toggle", "dark-mode"} - {t}).pop()
            expect(overlap).to_contain_text(other)
            expect(overlap).to_contain_text("src/theme.css")
        else:
            expect(overlap).to_have_count(0)
        rows = " ".join(block.locator(".dcr-file").all_inner_texts())
        assert "also changed" not in rows, (t, rows)
        repo = "acme-api" if t.startswith(("csv", "search")) else "acme-web"
        far = card.locator("p.dc-far")
        expect(far).to_contain_text("After Yes:")
        expect(far).to_contain_text("set for %s" % repo)
        label = card.locator("button.dc-yes .dc-btn-label").inner_text()
        failed = any(
            k.get("passed") is False
            for k in (c.get("review") or {}).get("checks") or []
        )
        if failed:
            assert label.startswith("Do it anyway"), (t, label)
            expect(card.locator("button.dc-yes")).to_have_class(
                re.compile("dc-yes-anyway")
            )
        else:
            assert label == "Looks great: commit, push, open PR", (t, label)
    assert any(
        any(
            k.get("passed") is False
            for k in (c.get("review") or {}).get("checks") or []
        )
        for c in reviews
    ), "no check card in the fleet has a failed check"


def test_c_the_diff_tab_has_the_same_files_and_says_who_else(fleet, surface):
    """P19c: the session's Diff tab lists the card's files, and a file another
    session changed says "also changed by" that session."""
    page = surface("desk", "")
    page.locator("li.inst[data-title='theme-toggle'] .meta .title").first.click()
    pane = page.locator("section.pane[data-title='theme-toggle']")
    expect(pane).to_be_visible(timeout=10_000)
    pane.locator("button.tile-tab[data-tab='diff']").click()
    heads = pane.locator(".diff-file .sd-file[data-file]")
    expect(heads.first).to_be_visible(timeout=10_000)
    files = sorted(
        heads.nth(i).get_attribute("data-file") for i in range(heads.count())
    )
    assert files == sorted(_diff_files(fleet, "theme-toggle")), files
    also = pane.locator("span.diff-facts[data-facts='src/theme.css'] .diff-fact-also")
    expect(also).to_contain_text("also changed by dark-mode", timeout=10_000)


# --------------------------------------------------------------------------- #
# d) several at once
# --------------------------------------------------------------------------- #
SELECT_ITEMS = [
    "All waiting on you",
    "All crashed or offline",
    "All finished",
    "All sleeping",
    "All working",
    "All idle or waiting their turn",
    "Every session",
]


def _boxes(page):
    return page.evaluate(
        "() => [...document.querySelectorAll('section.pane')].map(p => {"
        " const r = p.getBoundingClientRect(); return [p.dataset.title, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] })"
    )


def test_d_the_selection_bar_carries_every_verb_and_moves_nothing(fleet, surface):
    """P19d / SPEC §5.2.1: with nothing selected there is no bar; Ctrl+click
    three rows and the list's own head turns into it: the count, Close and
    Delete… on it, the rest under ⋯; no pane and no row moves; Esc clears."""
    page = surface("desk", "")
    expect(page.locator("section.pane").first).to_be_visible(timeout=15_000)
    expect(page.locator(".mf-selbar")).to_have_count(0)
    time.sleep(0.6)
    before = _boxes(page)
    for t in ("api-auth", "csv-polish", "release-notes"):
        page.locator("li.inst[data-title='%s'] .meta .title" % t).first.click(
            modifiers=["ControlOrMeta"]
        )
    bar = page.get_by_role("toolbar", name="Act on the 3 selected")
    expect(bar).to_be_visible()
    for word in ("Close", "Delete"):
        expect(bar.get_by_role("button", name=word).first).to_be_visible()
    # Nothing is in two places: the lower bar's copy is for a hidden list.
    expect(page.locator(".mf-selbar")).to_have_count(0)
    bar.get_by_role("button", name="More for the 3 sessions").click()
    menu = page.locator("[role=menu]").last
    for word in ("Message", "Sleep", "Wake", "Pause", "Move to", "route"):
        expect(menu).to_contain_text(re.compile(word, re.I))
    page.keyboard.press("Escape")
    time.sleep(0.6)
    assert _boxes(page) == before, "a pane moved when the selection started"
    page.keyboard.press("Escape")
    expect(bar).to_have_count(0)


def test_d_select_by_state_counts_as_needs_you_does_and_one_message_reaches_each(
    fleet, surface
):
    """P19d: Select ▾ offers every state with its count; "All waiting on you"
    picks exactly the sessions in Needs you's Waiting on you group; one
    message to "All working" reaches each of them, and the receipt counts."""
    d = fleet.decisions()
    waiting = sorted(
        {_title(c) for c in d["cards"] if c["band"] == "blocked" and _title(c)}
    )
    page = surface("desk", "")
    expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
    page.locator("#rail-select").click()
    items = page.locator("[role=menuitem]")
    labels = [
        items.nth(i).get_attribute("aria-label") or "" for i in range(items.count())
    ]
    for want in SELECT_ITEMS:
        assert any(lab.startswith(want) for lab in labels), (want, labels)
    first = next(lab for lab in labels if lab.startswith("All waiting on you"))
    assert first == "All waiting on you, %d" % len(waiting), (first, waiting)
    page.locator("[role=menuitem][aria-label^='All waiting on you']").click()
    picked = page.locator("li.inst.bulk-picked")
    expect(picked).to_have_count(len(waiting))
    got = sorted(
        picked.nth(i).get_attribute("data-title") for i in range(picked.count())
    )
    assert got == waiting, (got, waiting)
    page.keyboard.press("Escape")
    expect(picked).to_have_count(0)
    working = sorted(r["title"] for r in fleet.rows() if r.get("urgency") == 3)
    assert len(working) >= 3, working
    page.locator("#rail-select").click()
    page.locator("[role=menuitem][aria-label^='All working']").click()
    expect(picked).to_have_count(len(working))
    got = sorted(
        picked.nth(i).get_attribute("data-title") for i in range(picked.count())
    )
    assert got == working, (got, working)
    page.get_by_role("button", name=re.compile(r"^More for the \d+ sessions")).click()
    page.locator("[role=menu]").last.get_by_text(re.compile("^Message")).click()
    box = page.locator(".mf-selbar-msg textarea, .mf-selbar-msg input").first
    box.fill("use the new error format")
    box.press("Enter")
    expect(
        _said(page, "%d of %d sessions got it" % (len(working), len(working)))
    ).to_be_visible(timeout=10_000)


# --------------------------------------------------------------------------- #
# e) New: lines and names
# --------------------------------------------------------------------------- #
def _said(page, words: str):
    """``words`` where the person sees them: a toast, or, while the corner
    card is up, the one line in the bottom bar (never only in the bell)."""
    return page.locator(".ui-toast, .mf-notice-item").filter(has_text=words).first


def _new(page):
    page.locator("#new-btn, button:has-text('New')").first.click()
    box = page.locator("textarea#new-box")
    expect(box).to_be_visible(timeout=10_000)
    return box


def _home_new(page):
    """+ New on a desk: Home's field with New session chosen (a card a line,
    Start under them; "@name …" is an order to that session, never a start)."""
    page.locator("#new-btn").click()
    box = page.locator(".home-input")
    expect(box).to_be_visible(timeout=10_000)
    expect(page.locator(".home-mode[aria-checked=true]")).to_have_text("New session")
    return box


def _home_go(page):
    """Home's one primary under the field (Start 3, Send to api-auth…)."""
    return page.locator(".home-field-foot button.btn-primary").last


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_e_three_lines_offer_three_sessions_and_one_line_is_a_plain_start(
    fleet, surface, kind
):
    """P19e: three typed lines offer "3 sessions, one per line" or "One
    session with all 3 lines", and the button says Start 3 sessions; one line
    is a plain Start. (The burst itself is started in the timed walk.)"""
    page = surface(kind, "")
    if kind == "desk":
        box = _home_new(page)
        box.type("Add a health endpoint")
        start = _home_go(page)
        expect(start).to_have_text("Start", timeout=10_000)
        expect(page.locator("#home-new-together")).to_have_count(0)
        for line in ("Log slow queries", "Show the build number"):
            box.press("Shift+Enter")
            box.type(line)
        expect(page.locator(".home-plan")).to_have_count(3, timeout=10_000)
        together = page.locator("#home-new-together")
        expect(together).to_have_text("One session with all 3 lines")
        expect(start).to_have_text("Start 3")
        together.click()
        expect(page.locator(".home-plan")).to_have_count(1)
        expect(together).to_have_text("3 sessions, one per line")
        expect(start).to_have_text("Start")
        box.fill("")
        return
    box = _new(page)
    box.type("Add a health endpoint")
    start = page.locator("#new-describe-start")
    expect(start).to_contain_text("Start")
    expect(start).not_to_contain_text("sessions")
    expect(page.locator("#new-many")).to_have_count(0)
    for line in ("Log slow queries", "Show the build number"):
        box.press("Shift+Enter")
        box.type(line)
    many = page.locator("#new-many")
    expect(many).to_be_visible()
    expect(page.locator("#new-many-each")).to_contain_text("3 sessions, one per line")
    expect(page.locator("#new-many-one")).to_contain_text(
        "One session with all 3 lines"
    )
    expect(start).to_contain_text("Start 3 sessions")
    page.locator("#new-many-one").click()
    expect(start).not_to_contain_text("3 sessions")
    page.keyboard.press("Escape")


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_e_an_unknown_name_sends_nothing(fleet, surface, kind):
    """P19e: @name at the front sends to that session and starts none; a name
    that matches no session says so and Start is off."""
    page = surface(kind, "")
    if kind == "desk":
        box = _home_new(page)
        box.type("@api-auth use the new error format")
        said = page.locator("#home-sendto")
        expect(said).to_contain_text("Goes to api-auth")
        go = _home_go(page)
        expect(go).to_contain_text("Send to api-auth")
        expect(go).not_to_contain_text("Start")
        box.fill("")
        box.type("@no-such-name do it")
        expect(said).to_contain_text("No session is called @no-such-name")
        expect(go).to_be_disabled()
        # Enter sends nothing: the words stay, and Home has no new entry.
        entries = len(fleet.get("/api/home").get("entries") or [])
        box.press("Enter")
        page.wait_for_timeout(1500)
        expect(box).to_have_value("@no-such-name do it")
        assert len(fleet.get("/api/home").get("entries") or []) == entries
        box.fill("")
        return
    box = _new(page)
    box.type("@api-auth use the new error format")
    expect(page.locator("#new-sendto")).to_contain_text("api-auth")
    start = page.locator("#new-describe-start")
    expect(start).to_contain_text("Send to")
    expect(start).not_to_contain_text("Start")
    box.fill("")
    box.type("@no-such-name do it")
    expect(page.locator("#new-sendto")).to_contain_text(
        "No session is called @no-such-name"
    )
    expect(start).to_be_disabled()
    page.keyboard.press("Escape")


def test_e_two_names_send_to_both(fleet, surface):
    """P19e (T-176): "@api-auth @worker-ui …" says it goes to both, one wrong
    name holds the send for all of them, and Enter sends the words (the names
    taken off) to each and starts none."""
    titles = {r["title"] for r in fleet.rows()}
    sent_before = len(fleet.get("/api/router").get("items") or [])
    # + New on a desk is Home's field with New session chosen.
    page = surface("desk", "")
    box = _home_new(page)
    box.type("@api-auth @worker-uix use the new error format")
    said = page.locator("#home-sendto")
    expect(said).to_contain_text("No session is called @worker-uix", timeout=1_500)
    start = _home_go(page)
    expect(start).to_be_disabled()
    box.fill("")
    box.type("@api-auth @worker-ui use the new error format")
    expect(said).to_contain_text("Goes to api-auth and worker-ui", timeout=1_500)
    expect(start).to_contain_text("Send to 2 sessions", timeout=500)
    box.press("Enter")
    # Sent: the field is empty, and Home's thread has it (folded to one line
    # while New session is chosen; a press on that line brings it back.
    # Escape closes Home open large).
    expect(box).to_have_value("", timeout=5_000)
    page.locator(".home-fold").click()
    expect(page.locator(".home-leg").filter(has_text="api-auth").last).to_be_visible(
        timeout=10_000
    )
    # Each send waits for its session to take it (a working one takes it
    # next): both get it.
    deadline = time.time() + 40
    while True:
        items = (fleet.get("/api/router").get("items") or [])[sent_before:]
        if len(items) >= 2 or time.time() > deadline:
            break
        time.sleep(1)
    assert sorted(i["target"] for i in items) == ["api-auth", "worker-ui"], items
    # The words after the names, as Home's router sends a part (its first
    # letter set upright), the same to each.
    assert {i["text"] for i in items} == {"Use the new error format"}, items
    assert {r["title"] for r in fleet.rows()} == titles


# --------------------------------------------------------------------------- #
# f) Ideas wait
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_f_ideas_never_start_unasked(fleet, surface, kind):
    """P19f: the switch is off by default; Your list says ideas wait; the
    idea is still waiting and started no session; no page says an idea will
    start by itself, and Running by itself has no Ideas row."""
    assert fleet.get("/api/ideas/settings").get("auto") is False
    titles = {r["title"] for r in fleet.rows()}
    assert not any("graphql" in t.lower() for t in titles), titles
    page = surface(kind, "#your-list")
    sec = page.locator("section#ideas-section")
    expect(sec).to_have_attribute("data-auto", "off", timeout=15_000)
    expect(page.locator("#ideas-auto")).to_have_attribute("aria-checked", "false")
    expect(page.locator("#ideas-status")).to_contain_text(
        "Ideas wait here until you start one."
    )
    expect(sec).to_contain_text("Try a GraphQL layer")
    assert not IDEA_STARTS.search(_body(page)), IDEA_STARTS.search(_body(page))
    _hash(page, "#routes/running")
    expect(page.locator("section.rbi")).to_be_visible(timeout=10_000)
    assert not IDEA_STARTS.search(_body(page))
    expect(page.locator("li[data-row='ideas']")).to_have_count(0)
    assert "ideas" not in [
        r.get("id") for r in fleet.get("/api/unattended/running")["rows"]
    ]


# --------------------------------------------------------------------------- #
# g) Running by itself
# --------------------------------------------------------------------------- #
def _rbi_ids(page) -> list:
    return page.evaluate(
        "() => [...document.querySelectorAll('section.rbi .rl-group li')].map(li =>"
        " li.dataset.row || ('route:' + li.dataset.session))"
    )


@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_g_running_by_itself_lists_every_unattended_thing_with_one_stop(
    fleet, surface, kind
):
    """P19g: the page lists exactly the server's unattended rows, each with
    one Stop / Pause / Close; every working agent is on it; the tab and
    the heading say the same count."""
    api = fleet.get("/api/unattended/running")
    rows = api["rows"]
    assert len(rows) >= 6 and api["count"] == sum(
        1 for r in rows if r.get("state") == "running"
    )
    page = surface(kind, "#routes/running")
    sec = page.locator("section.rbi")
    expect(sec).to_be_visible(timeout=15_000)
    wait_for(lambda: len(_rbi_ids(page)) == len(rows), 10, what="every row drawn")
    assert sorted(_rbi_ids(page)) == sorted(r["id"] for r in rows), (
        _rbi_ids(page),
        [r["id"] for r in rows],
    )
    lis = sec.locator(".rl-group li")
    for i in range(lis.count()):
        li = lis.nth(i)
        own = [
            b.strip()
            for b in li.locator("button").all_inner_texts()
            if b.strip() in ROW_STOPS
        ]
        assert len(own) == 1, (li.inner_text(), own)
    working = {r["title"] for r in fleet.rows() if r.get("urgency") == 3}
    listed = {
        r["id"].split(":", 1)[1]
        for r in rows
        if r["id"].startswith(("agent:", "route:"))
    }
    assert working <= listed, (working, listed)
    expect(sec.locator(".rp-count").first).to_have_text(str(api["count"]))
    if kind == "desk":
        # At 390 px the Routes tabs are not drawn (see docs/qa/1.0-round-8.md).
        expect(
            page.locator("button.rp-tab:has-text('Running by itself') .rp-tab-n")
        ).to_have_text(str(api["count"]))


def test_g_the_routes_door_and_the_phone_count_sessions_on_routes_alike(fleet, surface):
    """P19g / SPEC §7.2: the lower bar's Routes door counts sessions on a
    route, the same number as the phone's "N on routes"."""
    on = [
        r["title"]
        for r in fleet.rows()
        if (r.get("flight") or {}).get("state")
        in ("running", "waiting_you", "paused", "halted")
    ]
    assert len(on) >= 2, on
    desk = surface("desk", "")
    expect(desk.locator("#view-routes-btn .lb-n")).to_have_text(
        str(len(on)), timeout=15_000
    )
    phone = surface("phone")
    expect(phone.locator("button.v1-pill[data-pill=routes]")).to_contain_text(
        "%d on routes" % len(on), timeout=15_000
    )


# --------------------------------------------------------------------------- #
# h) the sidebar's order; Auto shows at most four
# --------------------------------------------------------------------------- #
def test_h_the_sidebar_puts_what_waits_on_you_first_and_auto_shows_at_most_four(
    fleet, surface
):
    """P19h / SPEC §5.2: top-level rows run waiting → stopped → to check →
    working → idle, the longest wait first inside each (a lead sorts by its
    team's most urgent member); Auto draws at most four panes, and its menu
    says so."""
    page = surface("desk", "")
    expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
    time.sleep(1.0)  # the order settles 300 ms after the last change
    rows = {r["title"]: r for r in fleet.rows()}
    kids = {}
    for r in rows.values():
        if r.get("parent"):
            kids.setdefault(r["parent"], []).append(r["title"])
    order = [
        t
        for t in page.locator("ul#instance-list li.inst").evaluate_all(
            "ls => ls.map(l => l.dataset.title)"
        )
        if t in rows and not rows[t].get("parent")
    ]

    def rank(t):
        fam = [rows[t]] + [rows[k] for k in kids.get(t, [])]
        best = min(fam, key=lambda r: (r.get("urgency", 9), r.get("since") or 0))
        return (best.get("urgency", 9), best.get("since") or 0)

    ranks = [rank(t) for t in order]
    assert len(order) == len([r for r in rows.values() if not r.get("parent")]), order
    bad = [
        (order[i - 1], order[i])
        for i in range(1, len(order))
        if ranks[i - 1][0] > ranks[i][0]
    ]
    assert not bad, ("out of order: %s" % bad, list(zip(order, ranks)))
    tiles = page.locator("section.pane:not(.missing-pane):not(.loading-pane)")
    assert 1 <= tiles.count() <= 4, tiles.count()
    page.locator("#panes-btn").click()
    expect(
        page.locator("[role^=menuitem]").filter(has_text="Auto").first
    ).to_contain_text("up to 4")
    page.keyboard.press("Escape")


# --------------------------------------------------------------------------- #
# i) a team is one thing
# --------------------------------------------------------------------------- #
def test_i_a_team_is_one_thing(fleet, surface):
    """P19i / SPEC §5.2.2: the lead's chips add up to its workers; the fold
    hides and shows them; a worker's card names its lead; the Team tab lists
    every worker; closing the lead asks about its workers."""
    workers = sorted(
        r["title"] for r in fleet.rows() if r.get("parent") == "orchestrator"
    )
    assert len(workers) == 3, workers
    page = surface("desk", "")
    lead = page.locator("li.inst[data-title='orchestrator']")
    expect(lead).to_be_visible(timeout=15_000)
    chips = lead.locator(".team-chip")
    # In the row whatever its width; a narrow list hides them for the name's
    # room (SidebarRow.css), so they are counted, not looked at.
    expect(chips.first).to_be_attached()
    assert sum(_n(chips.nth(i).text_content()) for i in range(chips.count())) == len(
        workers
    )
    for w in workers:
        expect(page.locator("li.inst[data-title='%s']" % w)).to_be_visible()
    # Folding hides the workers; one that waits on you stays on the rail
    # (frontend/src/components/sidebar/railPin.ts: "a stopped worker is never
    # hidden", SPEC §5.2.2), and the chips stay.
    needs = {
        c["session"]["title"]
        for c in fleet.decisions()["cards"]
        if c["band"] in ("blocked", "trouble") and _title(c)
    }
    fold = lead.locator("button.row-flock")
    fold.click()
    expect(fold).to_have_attribute("aria-expanded", "false")
    for w in workers:
        row = page.locator("li.inst[data-title='%s']" % w)
        expect(row).to_be_visible() if w in needs else expect(row).to_be_hidden()
    expect(chips.first).to_be_attached()
    fold.click()
    for w in workers:
        expect(page.locator("li.inst[data-title='%s']" % w)).to_be_visible()
    lead.locator(".meta .title").first.click()
    pane = page.locator("section.pane[data-title='orchestrator']")
    expect(pane).to_be_visible(timeout=10_000)
    tab = pane.locator("[role=tab][data-tab=thread]")
    expect(tab).to_contain_text("Team %d" % len(workers))
    tab.click()
    team = pane.locator("div.team-tab")
    expect(team.locator("li.team-row")).to_have_count(len(workers), timeout=10_000)
    for w in workers:
        expect(team).to_contain_text(w)
    team.locator(".team-head button:has-text('Close')").click()
    dlg = page.locator(".ui-dlg.team-close")
    expect(dlg).to_be_visible()
    expect(dlg).to_contain_text("Close the lead only")
    expect(dlg).to_contain_text("Close the lead and its %d workers" % len(workers))
    page.keyboard.press("Escape")
    expect(dlg).to_have_count(0)
    assert fleet.row("orchestrator") is not None
    _hash(page, "#needs-you/worker-schema")
    expect(_card(page).locator(".dc-head-row")).to_contain_text(
        "in orchestrator’s team", timeout=10_000
    )


# --------------------------------------------------------------------------- #
# j) while you were away
# --------------------------------------------------------------------------- #
AWAY = [
    ("finished", "finished"),
    ("stopped", "stopped"),
    ("need", "need"),
    ("running", "running"),
]


@pytest.mark.parametrize("kind", ["desk", "narrow", "phone"])
def test_j_the_away_numbers_are_what_their_filters_list(fleet, surface, kind):
    """P19j / SPEC §6.4.1: after an absence the strip's four numbers are the
    server's; "need you" is the one count; each number lists that many."""
    a = fleet.get("/api/away")
    assert a.get("away") is True, a
    nums = {k: a[k]["count"] for k, _ in AWAY}
    assert nums["need"] == fleet.decisions()["count"], (
        nums,
        fleet.decisions()["count"],
    )
    assert nums["finished"] >= 1 and nums["stopped"] >= 1 and nums["running"] >= 1, nums
    if kind == "phone":
        page = surface("phone")
        strip = page.locator("section.v1-away")
        expect(strip).to_be_visible(timeout=15_000)
        for k, _ in AWAY:
            expect(strip.locator("button.v1-away-n[data-away=%s] b" % k)).to_have_text(
                str(nums[k])
            )
        return
    page = surface(kind, "#needs-you")
    strip = page.locator("section#away-strip")
    expect(strip).to_be_visible(timeout=15_000)
    for k, _ in AWAY:
        expect(strip.locator("#away-%s b" % k)).to_have_text(str(nums[k]))
    for k in ("finished", "stopped", "running"):
        strip.locator("#away-%s" % k).click()
        lst = page.locator("#away-list[data-filter=%s]" % k)
        expect(lst).to_be_visible()
        expect(lst.locator(".mf-away-row")).to_have_count(nums[k])
    if kind == "desk":
        # Leaving Needs you puts the strip away (SPEC §6.4.1), so the
        # Terminals line is looked at on a page that has not been there.
        line = surface("desk", "").locator("#away-line")
        expect(line).to_be_visible(timeout=10_000)
        for k, _ in AWAY:
            expect(line.locator("#away-line-%s" % k)).to_contain_text(str(nums[k]))


# --------------------------------------------------------------------------- #
# k) the corner card waits to be gone to
# --------------------------------------------------------------------------- #
def _one_calm_pane(page, title: str = "api-auth"):
    """Panes on screen: 1, on a session that asks nothing; then type in its
    terminal, so the keyboard is in a pane and every ask is off screen."""
    expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
    page.locator("#panes-btn").click()
    page.locator("[role^=menuitem]:has-text('1')").first.click()
    page.locator("li.inst[data-title='%s'] .meta .title" % title).first.click()
    pane = page.locator("section.pane[data-title='%s']" % title)
    expect(pane).to_be_visible(timeout=10_000)
    expect(
        page.locator("section.pane:not(.missing-pane):not(.loading-pane)")
    ).to_have_count(1)
    pane.locator(".xterm, .term, [class*=terminal]").first.click()
    return pane


def test_k_the_corner_card_takes_no_key_until_you_go_to_it(fleet, surface):
    """P19k / SPEC §6.6.1: while you type in a pane, an ask for a session not
    on screen shows in the corner without focus; Y and N go to your pane, not
    to the card; it never shows over Needs you or at 390 px."""
    page = surface("desk", "")
    pane = _one_calm_pane(page)
    corner = page.locator("aside.corner-card")
    expect(corner).to_be_visible(timeout=15_000)
    # Put every corner card away (Later), so the next one comes up while
    # the keyboard is in the pane: a new ask, worker-api's.
    for _ in range(8):
        if not corner.count():
            break
        corner.locator("button.corner-later, button.corner-later-text").first.click()
        time.sleep(0.3)
    expect(corner).to_have_count(0)
    pane.locator(".xterm, .term, [class*=terminal]").first.click()
    roles = json.loads(fleet.roles_path.read_text())
    calm = dict(roles.get("worker-api") or {})
    roles["worker-api"] = {
        **calm,
        "screen": "ask",
        "ask": {"tool": "Bash command", "command": "rm -rf tmp/cache"},
    }
    fleet.set_roles(roles)
    try:
        # The new ask, or a card put away earlier whose question changed:
        # either way it came up while the keyboard was in the pane.
        expect(corner).to_be_visible(timeout=20_000)
        expect(corner).to_have_attribute("data-armed", "false")
        time.sleep(0.6)  # past the card's guard: a key now would answer it
        assert not page.evaluate(
            "() => !!document.activeElement.closest('aside.corner-card')"
        ), "the corner card took the keyboard when it came up"
        n = fleet.decisions()["count"]
        page.keyboard.type("yn")
        time.sleep(1.0)
        assert fleet.decisions()["count"] == n, "Y or N answered a card nobody went to"
        expect(corner).to_have_attribute("data-armed", "false")
    finally:
        roles["worker-api"] = calm
        fleet.set_roles(roles)
        wait_for(
            lambda: not any(
                (c.get("session") or {}).get("title") == "worker-api"
                for c in fleet.decisions()["cards"]
            ),
            30,
            what="worker-api's ask to go",
        )
    expect(
        page.locator(".modal, .ui-dlg, [role=dialog][aria-modal=true]")
    ).to_have_count(0)
    _hash(page, "#needs-you")
    expect(page.locator("#decisions-view")).to_be_visible()
    expect(corner).to_have_count(0)
    narrow = surface("narrow", "")
    expect(narrow.locator("#todo-btn")).to_be_visible(timeout=15_000)
    time.sleep(1.0)
    expect(narrow.locator("aside.corner-card")).to_have_count(0)


def test_k_alt_a_with_no_corner_card_puts_no_yes_under_the_keyboard(fleet, surface):
    """SPEC §6.6.1 / F1: Alt+A goes to the corner card; with no corner card
    it must not move the keyboard onto a Yes button in a pop-up."""
    page = surface("desk", "")
    expect(page.locator("section.pane").first).to_be_visible(timeout=15_000)
    # The test before chose 1 pane, and the choice is kept: 6 panes put every
    # ask of this fleet on screen (Auto's 4 may show the lead, not its worker).
    page.locator("#panes-btn").click()
    # "6" then "small panes" with no space between: not \b.
    page.locator("[role^=menuitem]").filter(
        has_text=re.compile(r"^\s*6(?!\d)")
    ).first.click()
    expect(page.locator("section.pane:not(.missing-pane)")).to_have_count(
        6, timeout=10_000
    )
    time.sleep(0.6)
    if page.locator("aside.corner-card").count():
        # An ask is still off screen: Needs you, where no corner card is
        # ever up (SPEC §6.6.1), is the other place with none.
        _hash(page, "#needs-you")
        expect(page.locator("#decisions-view")).to_be_visible(timeout=10_000)
        time.sleep(0.6)
    expect(page.locator("aside.corner-card")).to_have_count(0)
    where = "() => (document.activeElement.className || '') + ' ' + (document.activeElement.innerText || '')"
    before = page.evaluate(where)
    page.keyboard.press("Alt+a")
    time.sleep(0.5)
    focus = page.evaluate(where)
    assert focus == before, (before, focus)
    assert "just this once" not in focus.lower(), focus
    # SPEC §14.2: Alt+A goes to the corner card; with none it opens no pop-up.
    expect(page.locator("#ask-dialog")).to_have_count(0)


# --------------------------------------------------------------------------- #
# words
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["desk", "narrow"])
def test_words_no_retired_word_on_the_main_pages(fleet, surface, kind):
    """SPEC §17 / P19 words: Retry, Router, Running routes, Queue, Inbox and
    "Approve &" are not on the main pages."""
    page = surface(kind, "")
    found = {}
    pages = (
        "",
        "#needs-you",
        "#routes/running",
        "#your-list",
        "#incoming",
        "#incoming/scheduled",
    )
    for h in pages if kind == "desk" else pages[:3]:
        _hash(page, h)
        time.sleep(0.7)
        body = _body(page)
        hits = [w for w in WORDS_NOT if re.search(w, body)]
        if hits:
            found[h or "#terminals"] = hits
    assert not found, found


# --------------------------------------------------------------------------- #
# The checks below change the fleet: an answer, a pick.
# --------------------------------------------------------------------------- #
def test_a_one_yes_takes_one_card_off_every_count(fleet, surface):
    """P19a: Y on a permission card answers it, and the page, the tab and the
    phone all count one fewer."""
    d = fleet.decisions()
    n = d["count"]
    page = surface("desk", "#needs-you/billing-export")
    card = _card(page)
    expect(card.locator(".dc-session")).to_contain_text(
        "billing-export", timeout=15_000
    )
    time.sleep(0.6)  # no answer for 500 ms after a card shows (askGuard.ts)
    card.focus()
    page.keyboard.press("y")
    fleet.set_screen("billing-export", "idle")  # the agent moves on after the answer
    wait_for(
        lambda: fleet.decisions()["count"] == n - 1, 15, what="the count to drop by one"
    )
    d2 = fleet.decisions()
    assert sum(d2["counts"].values()) == n - 1
    expect(page.locator("#dc-count")).to_have_text(str(n - 1), timeout=10_000)
    expect(page.locator("#todo-btn .lb-n")).to_have_text(str(n - 1))
    expect(page.locator("#dc-parts")).to_have_text(d2["parts"])
    phone = surface("phone")
    expect(phone.locator("button.v1-pill[data-pill=needs]")).to_contain_text(
        "%d need you" % (n - 1), timeout=15_000
    )


def _go_to_corner(page, corner, title):
    """The corner card of ``title``, gone to with Alt+A and past its guard;
    other sessions' cards in front of it are put away (Later)."""
    for _ in range(12):
        expect(corner).to_be_visible(timeout=20_000)
        up = (corner.get_attribute("aria-label") or "").replace(" asks you", "")
        if up == title:
            page.keyboard.press("Alt+a")
            expect(corner).to_have_attribute("data-armed", "true")
            time.sleep(0.6)  # clicks and keys are held for 500 ms after it shows
            return
        corner.locator("button.corner-later, button.corner-later-text").first.click()
        time.sleep(0.4)
    raise AssertionError("%s's card never came up in the corner" % title)


def _card_id(fleet, title):
    return next(
        (
            c["id"]
            for c in fleet.decisions()["cards"]
            if (c.get("session") or {}).get("title") == title and c["band"] == "blocked"
        ),
        None,
    )


def test_k_y_on_a_corner_card_that_sends_work_out_only_opens_it(fleet, surface):
    """P19k: a card whose Yes sends work out (search-index's route, paused
    before Push) has no Yes in the corner: Y opens it in Needs you, and
    nothing is answered."""
    mine = _card_id(fleet, "search-index")
    assert mine
    page = surface("desk", "")
    _one_calm_pane(page)
    corner = page.locator("aside.corner-card")
    _go_to_corner(page, corner, "search-index")
    expect(corner.locator(".corner-yes")).to_have_count(0)
    page.keyboard.press("y")
    page.wait_for_function(
        "() => location.hash.startsWith('#needs-you')", timeout=10_000
    )
    time.sleep(1.0)
    assert _card_id(fleet, "search-index") == mine, "Y in the corner answered it"


def test_c_a_pick_on_one_card_changes_that_card_only(fleet, surface):
    """P19c: the How far chip changes this card only: another card of the
    same project keeps its words and the project's rule stays."""
    rules_before = fleet.get("/api/carry").get("rules")
    page = surface("desk", "#needs-you/dark-mode")
    card = _card(page)
    expect(card.locator(".dc-session")).to_contain_text("dark-mode", timeout=15_000)
    card.locator("button.dc-far-chip").click()
    page.locator("[role^=menuitem][aria-label^='mark it reviewed']").click()
    expect(card.locator("button.dc-yes .dc-btn-label")).to_have_text(
        "Looks great: mark it reviewed", timeout=10_000
    )
    expect(card.locator("p.dc-far")).to_contain_text("this card only")
    expect(card.locator("button.dc-yes kbd")).to_have_text("Y")
    _hash(page, "#needs-you/theme-toggle")
    other = _card(page)
    expect(other.locator(".dc-session")).to_contain_text("theme-toggle", timeout=10_000)
    expect(other.locator("button.dc-yes .dc-btn-label")).to_have_text(
        "Looks great: commit, push, open PR"
    )
    assert fleet.get("/api/carry").get("rules") == rules_before


def test_k_y_on_a_plain_permission_in_the_corner_answers_it(fleet, surface):
    """Round 2: a plain permission is answered in the corner (its No's why is
    optional), in the prompt's own words as on Needs you (owner's laptop,
    update 2: one wording for the same answer in both places).
    worker-api asks ``ls build/corner``; Alt+A, then Y: the stub agent hears
    the key on its question screen (its record is written before the screen
    changes), and the card is gone."""
    page = surface("desk", "")
    _one_calm_pane(page)
    corner = page.locator("aside.corner-card")
    roles = json.loads(fleet.roles_path.read_text())
    calm = dict(roles.get("worker-api") or {})
    roles["worker-api"] = {
        **calm,
        "screen": "ask",
        "ask": {"tool": "Bash command", "command": "ls build/corner"},
    }
    fleet.set_roles(roles)
    try:
        wait_for(lambda: _card_id(fleet, "worker-api"), 30, what="worker-api's ask")
        _go_to_corner(page, corner, "worker-api")
        rows = corner.locator(".corner-block .ab-press")
        expect(rows.filter(has_text=re.compile(r"^\s*1\s*Yes$"))).to_be_visible()
        expect(rows.filter(has_text=re.compile(r"^\s*\d\s*No\b"))).to_be_visible()
        expect(corner.locator(".corner-yes, .corner-no")).to_have_count(0)
        before = len(fleet.keys_heard("worker-api"))
        page.keyboard.press("y")
        wait_for(
            lambda: len(fleet.keys_heard("worker-api")) > before,
            15,
            what="Y to reach worker-api",
        )
        heard = fleet.keys_heard("worker-api")[before:]
        assert heard[0]["screen"] == "ask", heard
        wait_for(lambda: not _card_id(fleet, "worker-api"), 20, what="its card to go")
        expect(
            page.locator("aside.corner-card[aria-label='worker-api asks you']")
        ).to_have_count(0, timeout=10_000)
    finally:
        roles["worker-api"] = calm
        fleet.set_roles(roles)
