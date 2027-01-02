"""The whole live round, walked as the person walks it (SPEC 6.10).

Work merged > the live check fails > Send it back > the agent fixes it >
the fix is merged > the live check runs again > passes > done, gone from
Not done yet. The agent is :mod:`._agent`'s stand-in: it changes its code
and commits when a note asks, and for a live check it really opens the
page served on 127.0.0.1 (what is on ``main``) and writes what it saw in
the form the prompt asks for. Merging is the person's ``git merge`` into
``main`` (there is no GitHub here), which is also the deploy.

At every stage the five places that speak about the work must say the same
thing (:func:`agree`): Needs you (``GET /api/decisions``), Not done yet
(``GET /api/work-open`` and its rows on the desk), the session's row
(``work`` on ``GET /api/instances`` and its line in the sidebar), the bell
(its alerts) and the phone's Home (``/m``). What each said is kept in
``timeline.json`` beside the failure artifacts.

The extras: a second failure after a first fix; the server restarted in the
middle of a live check and in the middle of "Being fixed"; the session
closed before the fix.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional

import pytest

from tests.e2e.liveround import _round
from tests.e2e.liveround._round import wait_for

TITLE = "banner"
#: How long a stage may take to show (a pass every few seconds while a check
#: runs, every minute otherwise; a new session's first look is the minute).
STAGE_S = 150


# --------------------------------------------------------------------------- #
# What each place says
# --------------------------------------------------------------------------- #
def _item(sb, title: str) -> Optional[dict]:
    got = sb.get("/api/work-open?done=1")
    return next((i for i in got.get("items") or [] if i.get("title") == title), None)


def said(sb, desk, phone, title: str = TITLE) -> Dict[str, object]:
    """One reading of every place, as plain data."""
    wo = sb.get("/api/work-open")
    listed = next((i for i in wo.get("items") or [] if i.get("title") == title), None)
    done = _item(sb, title)
    dec = sb.get("/api/decisions")
    cards = [
        (c.get("kind"), c.get("headline") or c.get("title") or "")
        for c in dec.get("cards") or []
        # A closed session's card is no session's: it names the work.
        if (c.get("session") or {}).get("title") == title
        or (
            not (c.get("session") or {}).get("title")
            and title in (c.get("headline") or c.get("title") or "")
        )
    ]
    every_card = [
        (c.get("kind"), (c.get("session") or {}).get("title"), c.get("headline"))
        for c in dec.get("cards") or []
    ]
    row = sb.row(title) or {}
    work = row.get("work") or {}
    desk_count = desk.evaluate(
        "() => { const n = document.querySelector('#lb-notdone .lb-n');"
        " return n ? Number(n.textContent.trim()) : 0; }"
    )
    nd = desk.evaluate(
        "(id) => { const r = id && document.getElementById('nd-row-' + id);"
        " if (!r) return null; return {stage: r.dataset.stage,"
        " text: r.textContent.replace(/\\s+/g, ' ').trim(),"
        " buttons: [...r.querySelectorAll('.nd-act button')].map(b => b.textContent.trim())}; }",
        (done or {}).get("id") or "",
    )
    side = desk.evaluate(
        "(t) => { for (const li of document.querySelectorAll('li.inst')) {"
        " if ((li.textContent || '').includes(t)) return li.textContent.replace(/\\s+/g, ' ').trim(); }"
        " return null; }",
        title,
    )
    bell = desk.evaluate(
        "() => { const b = document.getElementById('notif-btn');"
        " return b ? b.getAttribute('aria-label') : null; }"
    )
    ph = phone.evaluate(
        "() => { const b = document.getElementById('v1-notdone');"
        " return b ? b.getAttribute('aria-label') : null; }"
    )
    out = {
        "at": time.strftime("%H:%M:%S"),
        "open_stage": (listed or {}).get("stage"),
        "line": (listed or {}).get("line"),
        "why": (listed or {}).get("why"),
        "actions": (listed or {}).get("actions"),
        "all_stage": (done or {}).get("stage"),
        "counts": wo.get("counts"),
        "cards": cards,
        "decisions_count": dec.get("count"),
        "every_card": every_card,
        "row_stage": work.get("stage"),
        "row_line": work.get("line"),
        "row_merged": work.get("merged"),
        "desk_count": desk_count,
        "desk_row": nd,
        "sidebar": side,
        "bell": bell,
        "phone": ph,
    }
    # Every reading that differs from the last is kept (timeline.json).
    tl = sb.__dict__.setdefault("timeline", [])
    if not tl or {k: v for k, v in out.items() if k != "at"} != {
        k: v for k, v in tl[-1].items() if k != "at"
    }:
        tl.append(out)
    return out


def _open_total(counts: dict) -> int:
    return sum(
        int(counts.get(k) or 0)
        for k in ("building", "you", "deploy", "checking", "failed")
    )


def disagreements(s: Dict[str, object], stage: str) -> List[str]:
    """What does not say ``stage`` (``done``: gone from Not done yet)."""
    bad = []
    kinds = [k for k, _ in s["cards"]]  # type: ignore[union-attr]
    if "verify" in kinds:
        bad.append(
            "Needs you has a Verify card beside the live check's: %r" % s["cards"]
        )
    if stage == "done":
        if s["open_stage"] is not None:
            bad.append("Not done yet still lists it: %s" % s["open_stage"])
        if s["all_stage"] != "done":
            bad.append("its work is not done: %s" % s["all_stage"])
        if s["row_stage"] not in ("done", None):
            bad.append("its row's work says %s" % s["row_stage"])
        if s["cards"]:
            bad.append("Needs you still has %r" % s["cards"])
    else:
        if s["open_stage"] != stage:
            bad.append("Not done yet says %s, not %s" % (s["open_stage"], stage))
        closed = s["row_stage"] is None and s["sidebar"] is None
        if not closed and s["row_stage"] != s["open_stage"]:
            bad.append(
                "its row says %s, Not done yet %s" % (s["row_stage"], s["open_stage"])
            )
        if not closed and s["row_line"] != s["line"]:
            bad.append("its row reads %r, Not done yet %r" % (s["row_line"], s["line"]))
        if (s["desk_row"] or {}).get("stage") != stage:  # type: ignore[union-attr]
            bad.append("the desk's Not done yet row is %r" % (s["desk_row"],))
        want_card = {"failed": "live_check"}.get(stage)
        if want_card and want_card not in kinds:
            bad.append("Needs you has no %s card: %r" % (want_card, s["cards"]))
        if stage in ("building", "checking", "deploy") and s["cards"]:
            bad.append(
                "Needs you asks about work that waits on nobody: %r" % s["cards"]
            )
    total = _open_total(s["counts"])  # type: ignore[arg-type]
    if s["desk_count"] != total:
        bad.append(
            "the desk's Not done yet count is %s, the list %s"
            % (s["desk_count"], total)
        )
    phone_n = 0
    if s["phone"]:
        m = re.search(r"Not done yet, (\d+)", str(s["phone"]))
        phone_n = int(m.group(1)) if m else -1
    if phone_n != total:
        bad.append("the phone says %r, the list %s" % (s["phone"], total))
    if stage == "failed" and "went wrong" not in str(s["phone"] or ""):
        bad.append("the phone does not say it went wrong: %r" % s["phone"])
    if s["sidebar"] is None and s.get("row_stage") is not None:
        bad.append("the session's row is not in the sidebar")
    return bad


def agree(
    sb, desk, phone, stage: str, title: str = TITLE, timeout: float = STAGE_S
) -> dict:
    """Wait until every place says ``stage``; fail with what each said."""
    last: dict = {}

    def check():
        nonlocal last
        s = said(sb, desk, phone, title)
        last = s
        return not disagreements(s, stage) and s

    try:
        return wait_for(check, timeout, 1.0, "every place to say %s" % stage)
    except AssertionError:
        raise AssertionError(
            "the places do not agree on %s:\n  %s\nwhat they said: %r"
            % (stage, "\n  ".join(disagreements(last, stage)), last)
        ) from None


def open_not_done(desk) -> None:
    desk.goto(desk.url.split("#", 1)[0] + "#needs-you")
    desk.locator("#lb-notdone").click(timeout=30_000)
    desk.locator("#not-done").wait_for(timeout=15_000)


def send_back_in_browser(desk) -> None:
    btn = desk.get_by_role("button", name="Send it back: %s" % TITLE)
    btn.wait_for(timeout=30_000)
    btn.click()
    # The note form: send what the check saw, no words of the person's.
    form = desk.locator("form.nd-wrong")
    if form.count():
        form.locator("button[type=submit]").click()


def wait_listed(sb, stage: str, title: str = TITLE, timeout: float = STAGE_S) -> dict:
    return wait_for(
        lambda: (lambda i: i if i and i.get("stage") == stage else None)(
            _item(sb, title)
        ),
        timeout,
        1.0,
        "%s to be %s" % (title, stage),
    )


def built_and_merged(sb, desk, phone, **role) -> dict:
    sb.start_session(TITLE, **role)
    # The person sees it ready, then merges it (no GitHub: into main).
    item = wait_listed(sb, "you")
    agree(sb, desk, phone, "you")
    sb.merge(item["branch"])
    return item


def fix_committed(sb, n: int) -> None:
    wait_for(
        lambda: sb.agent_log().count("commit rc=0") >= n + 1,
        STAGE_S,
        1.0,
        "the agent's fix %d" % n,
    )


# --------------------------------------------------------------------------- #
# The main round
# --------------------------------------------------------------------------- #
def test_the_whole_round_from_merged_to_really_done(live, pages):
    sb = live
    desk, phone = pages
    open_not_done(desk)
    item = built_and_merged(sb, desk, phone)

    # The live check looks at the live page and finds the wrong words.
    s = agree(sb, desk, phone, "failed")
    assert s["line"].startswith("Live check failed"), s
    assert "Send it back" in (s["desk_row"] or {}).get("buttons", []), s
    first = sb.prompts(TITLE)
    assert first and ".mindflock_verify.json" in first[-1], first
    assert 'banner reads: "Open 5 days a week"' in _item(sb, TITLE)["evidence"]

    # Send it back, in the browser.
    send_back_in_browser(desk)
    s = agree(sb, desk, phone, "building", timeout=30)
    assert s["line"].startswith(("Sent back", "Being fixed")), s
    sb.let_fix_go(1)  # seen: no need to hold the fix the whole 40 s
    fix_committed(sb, 1)
    note = sb.prompts(TITLE)[-1]
    assert "does not work live" in note and "Open 5 days a week" in note, note

    # The fix is committed: it waits for its merge; nobody is asked about
    # the failure already sent back.
    s = wait_for(
        lambda: (
            lambda x: (
                x
                if x["open_stage"] in ("building", "you") and x["row_merged"] is False
                else None
            )
        )(said(sb, desk, phone)),
        STAGE_S,
        1.0,
        "the fix to be the new round",
    )
    # The agent may finish between two looks (building, then you): every
    # place must agree on the stage it is in now, not on the one it left.
    wait_for(
        lambda: (
            lambda x: x["open_stage"] in ("building", "you")
            and x["row_merged"] is False
            and not disagreements(x, x["open_stage"])
        )(said(sb, desk, phone)),
        STAGE_S,
        1.0,
        "every place to agree on where the fix is",
    )

    # The person merges the fix; the check runs again and passes.
    sb.merge(item["branch"])
    agree(sb, desk, phone, "done")
    done = _item(sb, TITLE)
    assert done["line"] == "Checked live, it works", done
    assert len(sb.prompts(TITLE)) == 3, [p[:80] for p in sb.prompts(TITLE)]
    assert sb.live_handler.hits, "nobody looked at the live page"


def _fixed_and_merged(sb, desk, phone, item: dict, n: int) -> None:
    """Send it back (in the browser), wait for fix ``n``, merge it."""
    send_back_in_browser(desk)
    agree(sb, desk, phone, "building", timeout=30)
    sb.let_fix_go(n)  # seen: no need to hold the fix the whole 40 s
    fix_committed(sb, n)
    wait_for(
        lambda: (lambda x: x if x["row_merged"] is False else None)(
            said(sb, desk, phone)
        ),
        STAGE_S,
        1.0,
        "fix %d to be the new round" % n,
    )
    sb.merge(item["branch"])


# --------------------------------------------------------------------------- #
# The extras
# --------------------------------------------------------------------------- #
def test_a_second_failure_after_the_first_fix(live, pages):
    sb = live
    desk, phone = pages
    open_not_done(desk)
    item = built_and_merged(sb, desk, phone, second_failure=True)
    agree(sb, desk, phone, "failed")
    _fixed_and_merged(sb, desk, phone, item, 1)
    # The first fix is not enough: the check sees it and says so again.
    s = agree(sb, desk, phone, "failed")
    assert 'banner reads: "Open 7 days"' in _item(sb, TITLE)["evidence"], s
    again = sb.prompts(TITLE)[-1]
    assert "re-check these first" in again, again
    _fixed_and_merged(sb, desk, phone, item, 2)
    agree(sb, desk, phone, "done")
    assert len(sb.prompts(TITLE)) == 5, [p[:80] for p in sb.prompts(TITLE)]


def test_the_server_restarts_mid_check_and_mid_fix(live, pages):
    sb = live
    desk, phone = pages
    open_not_done(desk)
    item = built_and_merged(sb, desk, phone, check_wait=40, fix_wait=40)
    wait_listed(sb, "checking")
    sb.restart()
    desk.reload()
    phone.reload()
    open_not_done(desk)
    # The check that was running is still the check, and its answer counts.
    s = agree(sb, desk, phone, "failed", timeout=STAGE_S)
    assert "Open 5 days a week" in _item(sb, TITLE)["evidence"], s
    send_back_in_browser(desk)
    wait_for(
        lambda: (
            lambda i: (
                i if i and (i.get("line") or "").startswith("Being fixed") else None
            )
        )(_item(sb, TITLE)),
        60,
        1.0,
        "Being fixed",
    )
    sb.restart()
    desk.reload()
    phone.reload()
    open_not_done(desk)
    s = agree(sb, desk, phone, "building", timeout=30)
    assert s["line"].startswith(("Being fixed", "Sent back")), s
    sb.let_fix_go(1)  # restarted mid-fix already: the rest is waiting
    fix_committed(sb, 1)
    wait_for(
        lambda: (lambda x: x if x["row_merged"] is False else None)(
            said(sb, desk, phone)
        ),
        STAGE_S,
        1.0,
        "the fix to be the new round",
    )
    sb.merge(item["branch"])
    agree(sb, desk, phone, "done")


def test_the_session_closed_before_the_fix(live, pages):
    sb = live
    desk, phone = pages
    open_not_done(desk)
    item = built_and_merged(sb, desk, phone)
    agree(sb, desk, phone, "failed")
    status, body = sb.post("/api/instances/%s/close" % TITLE)
    assert status < 400, (status, body)
    wait_for(lambda: sb.row(TITLE) is None, 60, 1.0, "the session to close")
    # Closed, it is still not done and still failed.
    s = agree(sb, desk, phone, "failed")
    send_back_in_browser(desk)
    # The note reopens its session, which fixes it.
    fix_committed(sb, 1)
    note = sb.prompts(TITLE)[-1]
    assert "does not work live" in note, note
    wait_for(
        lambda: (lambda x: x if x["row_merged"] is False else None)(
            said(sb, desk, phone)
        ),
        STAGE_S,
        1.0,
        "the fix to be the new round",
    )
    sb.merge(item["branch"])
    agree(sb, desk, phone, "done")
