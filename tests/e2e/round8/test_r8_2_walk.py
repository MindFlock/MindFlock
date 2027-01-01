"""The timed walk of T-186, driven by script on the round-8 fleet.

A person at 1280 px with sixteen sessions:

1. carries three finished sessions from "Ready to review" to "PR open"
   (each project has a bare ``origin`` in the scratch dir; ``gh`` is a
   stand-in that opens the PR), the shortest way the app offers: the row's
   status icon opens that session's card, then the card's one button;
2. starts a burst of three new tasks: + New (Home's field, New session),
   three lines, Start 3.

Every trusted click and key is counted in the page (typing into a text box is
counted apart from keys), with the time each step took and every place the
script had to look for something, wait or press again. The numbers are held
to SPEC §6.9 ("Ready to review → committed, pushed, PR open: 2") and §8.7
("Start three tasks at once: 3"); the record is written to
``tests/e2e/_artifacts/round8/walk.json`` and read into
``docs/qa/1.0-round-8.md``.
"""

from __future__ import annotations

import json
import subprocess
import time

import pytest

from tests.e2e.round8 import keys_log
from tests.e2e.round8._fleet import WALK_BURST, WALK_SHIP, settle, wait_for
from tests.e2e.round8.conftest import ARTIFACTS

expect = pytest.importorskip("playwright.sync_api").expect

#: Counts every trusted pointer press and key press in the page. Keys typed
#: into a text box are "typed"; Shift, Ctrl, Alt and Meta alone are not
#: counted; Shift+Enter in a text box is a "line" (it adds a line).
COUNTER = r"""
(() => {
  const r = window.__r8 = { clicks: 0, keys: 0, typed: 0, lines: 0, log: [], opened: [] };
  // A tab the page opens takes the keyboard: where it was then (a PR that
  // arrived while the person typed in Home took four letters, CI).
  const open = window.open;
  window.open = function (...a) {
    const el = document.activeElement;
    r.opened.push([String(a[0]).slice(0, 80), el ? el.tagName + "." + String(el.className || "").slice(0, 40) : "", Date.now()]);
    return open.apply(this, a);
  };
  const what = (el) => {
    if (!el || !el.closest) return "";
    const b = el.closest("button, [role=menuitem], [role=menuitemcheckbox], [role=tab], a, li.inst, textarea, input");
    const t = b || el;
    return (t.tagName + (t.id ? "#" + t.id : "") + " " + ((t.getAttribute && (t.getAttribute("aria-label") || "")) || (t.innerText || "")).replace(/\s+/g, " ").slice(0, 60)).trim();
  };
  addEventListener("pointerdown", (e) => {
    if (!e.isTrusted) return;
    r.clicks++; r.log.push(["click", what(e.target), Date.now()]);
  }, true);
  addEventListener("keydown", (e) => {
    if (!e.isTrusted || ["Shift", "Control", "Alt", "Meta"].includes(e.key)) return;
    const t = e.target;
    const field = t && (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.isContentEditable);
    if (field && e.key === "Enter" && e.shiftKey) { r.lines++; return; }
    if (field && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { r.typed++; return; }
    r.keys++; r.log.push(["key", (e.shiftKey ? "Shift+" : "") + (e.altKey ? "Alt+" : "") + e.key, what(t), Date.now()]);
  }, true);
})();
"""

#: SPEC §6.9 and §8.7: the most a person should need.
SPEC_SHIP_EACH = 2
SPEC_BURST = 3

#: Each ship's step, for the check after the walk.
NEXT: list = []
#: Each shipped session that came back into Needs you while its PR was on
#: the way, for the check after the walk.
BACK: dict = {}
#: Each Yes a toast sat on when its card came up, for the check after.
COVERED: list = []


def _counts(page) -> dict:
    return page.evaluate(
        "() => ({clicks: __r8.clicks, keys: __r8.keys, typed: __r8.typed, lines: __r8.lines, log: __r8.log.slice()})"
    )


def _delta(a: dict, b: dict) -> dict:
    return {k: b[k] - a[k] for k in ("clicks", "keys", "typed", "lines")}


def _covered(page, loc) -> str:
    """What sits on top of ``loc``'s centre, when it is not ``loc`` itself."""
    return page.evaluate(
        """(el) => { const r = el.getBoundingClientRect();
        const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        if (!top || el.contains(top)) return "";
        const c = top.closest("[class]"); return (c ? c.className : top.tagName) + ": " + (top.innerText || "").slice(0, 60); }""",
        loc.element_handle(),
    )


def _toasts(page) -> list:
    return page.evaluate(
        "() => [...document.querySelectorAll('.ui-toasts > *')].map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim()).filter(Boolean)"
    )


def _toasts_by_one(page) -> list:
    """``[(element, words, toast id)]`` of the toasts on screen, each toast
    by its own element: a toast that updates its words in place stays one
    toast. The toast id is ui/Toast's (``answer:<session>`` for an answer's
    own toast, lib/answerToast)."""
    return [
        tuple(x)
        for x in page.evaluate(
            "() => [...document.querySelectorAll('.ui-toasts > *')].map(e => {"
            " if (!e.__walkId) e.__walkId = (window.__walkIds = (window.__walkIds || 0) + 1);"
            " return [e.__walkId, (e.innerText || '').replace(/\\s+/g, ' ').trim(),"
            " e.getAttribute('data-toast-id') || '']; })"
            ".filter(x => x[1])"
        )
    ]


def _remote_has(fleet, repo: str, branch: str) -> bool:
    out = subprocess.run(
        [
            "git",
            "ls-remote",
            str(fleet.repos_dir / (repo + ".git")),
            "refs/heads/" + branch,
        ],
        capture_output=True,
        text=True,
    ).stdout
    return bool(out.strip())


def test_walk_three_finished_sessions_to_an_open_pr_and_a_burst_of_three(
    fleet, _browser
):
    settle(fleet)
    record = {
        "ship": [],
        "burst": {},
        "notes": [],
        "spec": {"ship_each": SPEC_SHIP_EACH, "burst": SPEC_BURST},
    }
    ctx = _browser.new_context(
        viewport={"width": 1280, "height": 800}, color_scheme="dark"
    )
    ctx.add_init_script(
        "localStorage.setItem('mf_welcome_tour','true');localStorage.setItem('mf_hints','false');"
    )
    ctx.add_init_script(COUNTER)
    page = ctx.new_page()
    try:
        page.goto(fleet.base_url + "/")
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        expect(page.locator("li.inst").first).to_be_visible(timeout=15_000)
        rows = {r["title"]: r for r in fleet.rows()}
        cards = {
            c["session"]["title"]: c
            for c in fleet.decisions()["cards"]
            if c.get("session")
        }
        for t in WALK_SHIP:
            assert cards.get(t, {}).get("kind") == "review", (t, cards.get(t))
        # ---------------------------------------------------------------- 1
        t_walk = time.time()
        for t in WALK_SHIP:
            step = {
                "session": t,
                "branch": rows[t].get("branch")
                or rows[t].get("Branch")
                or "crustacean/" + t,
            }
            before = _counts(page)
            t0 = time.time()
            card = page.locator("#decisions-view article.dc-card[data-size=full]").first
            shown = card.count() and t in (
                card.locator(".dc-session").inner_text() or ""
            )
            if shown:
                step["opened_by"] = "already on screen: the card after the last answer"
            else:
                # On Needs you its list takes the sidebar's place: the row is
                # picked there; from any other view, by the sidebar's icon.
                queue = page.locator("#dc-queue")
                if queue.is_visible():
                    row = queue.locator("button.dc-q-btn", has_text=t).first
                    step["opened_by"] = "its row in the Needs you list"
                else:
                    row = page.locator("li.inst[data-title='%s'] button.row-status" % t)
                    step["opened_by"] = "the row's status icon"
                if not row.is_visible():
                    record["notes"].append(
                        "%s: its row was below the fold; scrolled to find it" % t
                    )
                    row.scroll_into_view_if_needed()
                row.click()
            expect(card.locator(".dc-session")).to_contain_text(t, timeout=10_000)
            yes = card.locator("button.dc-yes")
            expect(yes).to_contain_text("Looks great: commit, push, open PR")
            on_top = _covered(page, yes)
            if on_top:
                record["notes"].append(
                    "%s: the Yes button was covered by %s" % (t, on_top)
                )
                COVERED.append((t, on_top))
            time.sleep(
                0.6
            )  # the card takes no answer for 500 ms after it shows (askGuard.ts)
            yes.click()
            step["seconds_to_answer"] = round(time.time() - t0, 2)
            step["answered_at"] = time.time()
            after = _counts(page)
            step["counts"] = _delta(before, after)
            step["log"] = after["log"][len(before["log"]) :]
            # What the person sees next: the next card (same group, SPEC §6.3),
            # read once it is there (the top card names another session, or
            # none is left), not after a set wait; and the toasts.
            nxt = page.locator(
                "#decisions-view article.dc-card[data-size=full] .dc-session"
            )

            # Every toast seen from the press until the next card is up, and
            # for no less than the 0.8 s the walk once waited: one answer,
            # one toast is read over the whole of it, never one look.
            seen_toasts: dict = {}  # each toast's element → its last words
            answer_els: set = set()  # the elements of this answer's own toast

            def _look():
                for k, x, tid in _toasts_by_one(page):
                    seen_toasts[k] = x
                    if tid == "answer:" + t:
                        answer_els.add(k)

            def _moved_on():
                _look()
                if time.time() - step["answered_at"] < 0.8:
                    return False
                try:
                    return not nxt.count() or nxt.first.inner_text().strip() != t
                except Exception:  # noqa: BLE001 — the card being replaced
                    return False

            try:
                wait_for(_moved_on, 20, 0.1, "the card after %s" % t)
            except AssertionError:
                record["notes"].append("%s: its card stayed on top" % t)
            step["next_card"] = nxt.first.inner_text() if nxt.count() else ""
            cards_now = fleet.decisions()["cards"]
            bands = {
                (c.get("session") or {}).get("title"): c.get("band") for c in cards_now
            }
            step["next_band"] = bands.get(step["next_card"].strip())
            if step["next_band"] is None and nxt.count():
                # A card of no one session (two sessions change one file: its
                # face names the project): its band by its kind.
                kind = page.locator(
                    "#decisions-view article.dc-card[data-size=full]"
                ).first.get_attribute("data-kind")
                step["next_kind"] = kind
                step["next_band"] = next(
                    (
                        c.get("band")
                        for c in cards_now
                        if c.get("kind") == kind
                        and not (c.get("session") or {}).get("title")
                    ),
                    None,
                )
            step["to_check_left"] = sorted(
                x for x, band in bands.items() if x and band == "to_check" and x != t
            )
            NEXT.append(step)
            _look()
            step["toasts"] = list(seen_toasts.values())
            step["answer_toast_elements"] = len(answer_els)
            record["ship"].append(step)
        # ---------------------------------------------------------------- 2
        # The burst, straight after: a person does not wait for the PRs.
        before = _counts(page)
        n0 = len(fleet.rows())
        t0 = time.time()
        # + New is Home's field in New session mode: the three lines become
        # three cards, one per line, and the field's one button starts them.
        page.locator("#new-btn").click()
        box = page.locator(".home-input")
        expect(box).to_be_focused(timeout=10_000)
        keys_log.start(page, ".home-input")
        for i, line in enumerate(WALK_BURST):
            if i:
                box.press("Shift+Enter")
            box.type(line)
        # Every letter of every line, as typed. No tab opened by the page
        # while the person typed (it takes the keyboard: offerUrl).
        typed = box.input_value()
        opened = page.evaluate("() => window.__r8.opened")
        while_typing = [
            o for o in opened if o[1].split(".")[0] in ("TEXTAREA", "INPUT", "SELECT")
        ]
        assert not while_typing, (
            "a tab opened while the person typed",
            while_typing,
            typed,
            keys_log.story(page),
        )
        assert typed == "\n".join(WALK_BURST), (typed, keys_log.story(page))
        plans = page.locator(".home-plans .home-plan")
        expect(plans).to_have_count(len(WALK_BURST), timeout=40_000)
        expect(page.locator(".home-plans .home-plan-line")).to_have_text(
            list(WALK_BURST)
        )
        start = page.locator(".home-field-foot button.btn-primary").last
        expect(start).to_have_text("Start %d" % len(WALK_BURST), timeout=40_000)
        project = page.locator(".home-plans").get_by_text("acme-web").first.is_visible()
        start.click()
        after = _counts(page)
        burst = {
            "counts": _delta(before, after),
            "log": after["log"][len(before["log"]) :],
            "project_chip_was_acme_web": project,
        }
        # Started: the field is empty again, ready for the next thing.
        expect(box).to_have_value("", timeout=15_000)
        record["burst"] = burst
        # ---------------------------------------------------------------- waits
        # Every PR open (the stand-in gh has it, origin has the branch); what
        # the toasts said meanwhile; whether a shipped session came back as a
        # card while its PR was being opened.
        seen, back = [], {}
        shipped = {st["session"] for st in record["ship"]}
        # Until every PR is open (the state); the bound only guards a hang.
        end = time.time() + 240
        while time.time() < end and len(fleet.prs()) < len(WALK_SHIP):
            for x in _toasts(page):
                if x not in seen:
                    seen.append(x)
            for c in fleet.decisions()["cards"]:
                t = (c.get("session") or {}).get("title")
                if t in shipped and t not in back:
                    back[t] = {
                        "kind": c.get("kind"),
                        "yes": (c.get("yes") or {}).get("label"),
                        "at": round(time.time(), 1),
                    }
            time.sleep(0.4)
        record["toasts_while_shipping"] = seen
        record["came_back_as_a_card"] = back
        BACK.update(back)
        for step in record["ship"]:
            t, branch = step["session"], step["branch"]
            proj = "acme-api" if t.startswith("csv") else "acme-web"
            got = fleet.prs().get(branch)
            step["pr"] = got[-1]["url"] if got else None
            step["pushed"] = _remote_has(fleet, proj, branch)
            row = page.locator("li.inst[data-title='%s']" % t)
            step["row_says"] = (
                (row.get_attribute("aria-label") or "") if row.count() else "(row gone)"
            )
        record["seconds_three_prs"] = round(time.time() - t_walk, 1)
        page.screenshot(path=str(ARTIFACTS / "walk-after-ship.png"))
        for step in record["ship"]:
            at = [
                c["t"]
                for c in fleet.gh_calls()
                if c["argv"][:2] == ["pr", "create"] and step["branch"] in c["argv"]
            ]
            step["seconds_to_pr"] = (
                round(at[0] - step["answered_at"], 1) if at else None
            )

        # The burst's three: made, and each started or waiting for memory.
        # Waited for by the state of the burst's own entry in Home, every
        # line settled (sent: its session made; or failed), never by a
        # clock: on a slow machine the PRs above take longer and the starts
        # behind them too. (The bound only guards a hang: a line kept at its
        # Start right offer starts by itself at 2 minutes and settles.)
        def _burst_legs():
            for e in fleet.get("/api/home").get("entries") or []:
                if WALK_BURST[0] in str(e.get("text") or ""):
                    return e.get("legs") or []
            return []

        try:
            wait_for(
                lambda: len(_burst_legs()) == len(WALK_BURST)
                and all(
                    l.get("state") in ("sent", "failed", "undone")
                    for l in _burst_legs()
                ),
                180,
                0.5,
                "the burst's three lines settled",
            )
        except AssertionError as err:
            burst["error"] = str(err)
        burst["legs"] = [
            {
                "state": l.get("state"),
                "session": l.get("session"),
                "start": (l.get("start") or {}).get("step"),
            }
            for l in _burst_legs()
        ]
        new = [r for r in fleet.rows() if r["title"] not in rows]
        burst["sessions"] = sorted(r["title"] for r in new)
        burst["seconds_to_all_made"] = round(time.time() - t0, 1)
        # Each new row says how it is (started, or waiting for memory) once
        # it has a status at all.
        try:
            wait_for(
                lambda: all((fleet.row(r["title"]) or {}).get("status") for r in new),
                30,
                0.5,
                "the new rows' status",
            )
        except AssertionError:
            pass
        burst["status"] = {
            r["title"]: (fleet.row(r["title"]) or {}).get("status") for r in new
        }
        burst["memory_gate"] = page.locator("text=new agents wait").count() > 0
        page.screenshot(path=str(ARTIFACTS / "walk-after-burst.png"))
    finally:
        record["gh_calls"] = [
            c["argv"][:3] for c in fleet.gh_calls() if c["argv"][:2] == ["pr", "create"]
        ]
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        (ARTIFACTS / "walk.json").write_text(json.dumps(record, indent=1, default=str))
        print(
            "\nWALK "
            + json.dumps(
                {k: v for k, v in record.items() if k != "gh_calls"}, default=str
            )
        )
        ctx.close()
    # The numbers against the SPEC.
    for step in record["ship"]:
        assert step.get("pr"), ("no PR opened", step)
        assert step["pushed"], ("the branch is not on origin", step)
        acts = step["counts"]["clicks"] + step["counts"]["keys"]
        assert acts <= SPEC_SHIP_EACH, (
            "%s took %d actions, SPEC §6.9 says %d"
            % (step["session"], acts, SPEC_SHIP_EACH),
            step,
        )
    b = record["burst"]
    assert len(b.get("sessions") or []) == len(WALK_BURST), b
    acts = b["counts"]["clicks"] + b["counts"]["keys"]
    assert acts + 1 <= SPEC_BURST, (
        "the burst took %d actions plus typing; SPEC §8.7 says %d" % (acts, SPEC_BURST),
        b,
    )


def test_after_a_yes_the_next_card_is_the_next_of_the_same_group():
    """SPEC §6.3: "After an answer the next card is the next one in the same
    group, so a run of permissions is not interrupted by a review." Read from
    the walk's three ships: each left other cards to check."""
    steps = [st for st in NEXT if st.get("to_check_left")]
    assert steps, "the walk recorded no ship"
    wrong = [
        (st["session"], st["next_card"], st["next_band"])
        for st in steps
        if st["next_band"] != "to_check"
    ]
    assert not wrong, wrong


def test_a_shipped_session_does_not_come_back_while_its_pr_is_on_the_way():
    """Walk item 3: between the push and the PR each shipped session came
    back as "Ready for PR · Open the PR" and the count went up. It comes back
    only if the PR fails or nothing will open one."""
    assert NEXT, "the walk recorded no ship"
    assert not BACK, BACK


def test_one_answer_shows_one_toast():
    """Walk item 5 / SPEC §6.3: "Looks great: commit, push, open PR ·
    csv-polish" and "Marked reviewed. Committing, pushing and opening a PR
    into main" came as two toasts for one answer; in one run the third ship
    showed two. Every ship's answer shows exactly one toast on screen, by
    its id (ui/Toast ``data-toast-id``), from the press until the next card
    is up: never two, and never none (gone into the bell, under "N more",
    because the corner card was up). The first ship also has no second
    toast in other words about it."""
    assert NEXT, "the walk recorded no ship"
    wrong = [
        (st["session"], st["answer_toast_elements"], st["toasts"])
        for st in NEXT
        if st["answer_toast_elements"] != 1
    ]
    assert not wrong, wrong
    first = NEXT[0]
    t = first["session"]
    about = [
        x
        for x in first["toasts"]
        if t in x or x.startswith("Marked reviewed") or x.startswith("Looks great")
    ]
    assert len(about) <= 1, first["toasts"]


def test_no_toast_covers_the_yes_during_the_walk():
    """Walk item 4: on two of three ships the notifications nudge sat over
    the card's Yes."""
    assert NEXT, "the walk recorded no ship"
    assert not COVERED, COVERED
