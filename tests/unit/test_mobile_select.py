"""Several at once on the phone (T-174's phone half, SPEC §11, §5.2.1):
mobile-select.js's rules run under node, and the page's wiring read as text.

The phone's bar says what the desktop's says: each verb says how many of the
selection it applies to and names the ones it skips, with the desktop's
words (frontend/src/components/sidebar/SelectionBar.tsx). Close is instant
with one Undo and asks first when a picked session is working, asking you
something or has files nobody committed. An answer-only phone gets none of
it: its long press opens the session's sheet as before."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
SEL = STATIC / "mobile-select.js"
HOME = STATIC / "mobile-home.js"
MOBILE = STATIC / "mobile.js"
HTML = STATIC / "mobile.html"
BAR = ROOT / "frontend" / "src" / "components" / "sidebar" / "SelectionBar.tsx"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def run(expr: str):
    code = (
        f"const S = require({json.dumps(str(SEL))});\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# Five picked sessions, one of each kind the rules tell apart.
ROWS = """[
  S.judge({ title: "api-auth" }, "working"),
  S.judge({ title: "docs-refresh" }, "working"),
  S.judge({ title: "flaky-ci" }, "asleep"),
  S.judge({ title: "tidy-up", diff_stat: { uncommitted: { files: 3 } } }, "idle"),
  S.judge({ title: "mac-mini::search", device: "mac-mini" }, "idle"),
]"""


def test_each_verb_says_how_many_it_applies_to():
    vs = run(f"S.verbs({ROWS}).map(v => [v.key, v.label, v.count, v.off])")
    assert vs == [
        ["message", "Message\u2026", "all 5", False],
        ["sleep", "Sleep", "1 of 5", False],
        ["pause", "Pause", "2 of 5", False],
        ["move", "Move to", "4 of 5", False],
        ["close", "Close", "all 5", False],
    ]


def test_sleep_names_the_ones_it_skips_in_the_desktops_words():
    out = run(
        f"""(() => {{ const a = S.sleepApplies({ROWS});
        return [a.apply, S.doneLine("Put " + S.ofThem(a.apply.length, 5) + " to sleep", a.skip)]; }})()"""
    )
    assert out[0] == ["tidy-up"]
    assert out[1] == (
        "Put 1 of them to sleep \u00b7 api-auth and docs-refresh are working, "
        "flaky-ci is already asleep, mac-mini::search is on another computer"
    )


def test_a_verb_that_applies_to_none_is_greyed_and_says_why():
    vs = run(
        """S.verbs([S.judge({ title: "a" }, "working"), S.judge({ title: "b" }, "asleep")])
        .filter(v => v.off).map(v => [v.key, v.why])"""
    )
    assert vs == [
        ["sleep", "None of them can sleep now: 1 is working, 1 is already asleep"]
    ]
    one = run(
        """S.verbs([S.judge({ title: "a" }, "idle")]).filter(v => v.off).map(v => [v.key, v.why])"""
    )
    assert one == [["pause", "It is not working: 1 is not working"]]


def test_pause_applies_to_the_working_ones_only():
    a = run(f"S.pauseApplies({ROWS})")
    assert a["apply"] == ["api-auth", "docs-refresh"]
    assert {s["title"]: s["one"] for s in a["skip"]} == {
        "flaky-ci": "is not working",
        "tidy-up": "is not working",
        "mac-mini::search": "is not working",
    }


def test_someone_elses_session_is_left_alone_by_every_verb():
    vs = run(
        """S.verbs([S.judge({ title: "pal::x", remote_peer: "pal" }, "idle")]).map(v => [v.key, v.off])"""
    )
    assert all(off for _, off in vs)


def test_the_message_receipt_counts_like_the_desktops():
    assert run("S.receiptText(3, 3, [], [])") == "3 of 3 sessions got it"
    assert run(
        'S.receiptText(1, 3, [{ name: "b", why: "it answered 500\\nmore" }], ["c"])'
    ) == (
        "1 of 3 sessions got it \u00b7 c gets it when it can take it \u00b7 b: it answered 500"
    )


def test_close_asks_first_only_when_something_would_be_lost():
    risks = run(f"S.closeRisks({ROWS})")
    assert risks == [
        "api-auth is working: its turn stops",
        "docs-refresh is working: its turn stops",
        "tidy-up has 3 files nobody committed (kept in its folder)",
    ]
    assert run('S.closeRisks([S.judge({ title: "q" }, "asks")])') == [
        "q is asking you something: the question goes unanswered"
    ]
    assert run('S.closeRisks([S.judge({ title: "z" }, "landed")])') == []


def test_the_done_lines_match_the_desktop():
    assert run('S.bulkEndText("Closed", 4, 4, "")') == "Closed 4 sessions"
    assert run('S.bulkEndText("Closed", 3, 4, S.keptText(2))') == (
        "Closed 3 of 4 sessions \u00b7 2 worker sessions kept running"
    )
    assert [run(f"S.ofThem({k}, {n})") for k, n in ((1, 1), (3, 3), (1, 3))] == [
        "it",
        "all 3",
        "1 of them",
    ]


def test_the_words_are_the_desktops_words():
    """Every reason and line the phone shows is copied from SelectionBar.tsx."""
    bar = BAR.read_text()
    sel = SEL.read_text()
    for words in (
        '"is working", "are working"',
        '"is already asleep", "are already asleep"',
        '"is on another computer", "are on other computers"',
        '"is not working", "are not working"',
        "is working: its turn stops",
        "is asking you something: the question goes unanswered",
        "nobody committed (kept in its folder)",
        " gets it when it can take it",
        "None of them can sleep now",
        "None of them is working",
        " will pause at the end of ",
    ):
        assert words in bar, words
        assert words in sel, words
    # The after-note of a Close is the desktop's sessionActions.ts word.
    actions = (ROOT / "frontend" / "src" / "lib" / "sessionActions.ts").read_text()
    assert "worker sessions kept running" in actions
    assert "worker sessions kept running" in sel


def test_close_is_one_request_and_undo_reopens_from_recently_closed():
    sel = SEL.read_text()
    assert '"/api/instances/end", { titles: local, wipe: false, scrub: false }' in sel
    assert '"/api/recently-closed"' in sel
    assert "/reopen" in sel
    assert "UNDO_MS = 10000" in sel
    # The rows go at the tap (mobile.js's beginEnd), and come back if refused.
    assert 'hook("begin")(t)' in sel and 'hook("refused")(t)' in sel


def test_pause_waits_for_the_turn_to_end_then_pauses():
    sel = SEL.read_text()
    assert 'hook("state")(t) === "working"' in sel
    assert '"/pause"' in sel
    assert "/send" in sel and "dialog_safe: true" in sel


def test_long_press_selects_only_on_a_phone_that_may_act():
    home = HOME.read_text()
    mob = MOBILE.read_text()
    sel = SEL.read_text()
    # Home: long press selects when the phone may act, else opens the sheet.
    assert 'if (hook("selectable")()) hook("pick")(title);' in home
    assert 'else hook("press")(title);' in home
    # While selecting, a tap adds or drops a row instead of opening it.
    assert 'if (hook("selecting")()) { hook("pick")(title); return; }' in home
    # Selectable only once the phone is known to do more than answer.
    assert "return S.mounted && S.answerOnly === false;" in sel
    assert "answerOnly: v1AnswerOnly," in mob
    assert "window.MindFlockSelect.mount({" in mob
    assert '<script src="/mobile-select.js"></script>' in HTML.read_text()


def test_long_press_keeps_out_of_scrolls_and_text_selection():
    home = HOME.read_text()
    # A finger that moves cancels the press (a scroll), and the click that
    # ends a long press does not toggle the row it just picked.
    assert "Math.abs(ev.clientX - x0) > 10" in home or "> 10" in home
    assert "justLong(title)" in home
    css = (STATIC / "mobile.css").read_text()
    row = css[css.index(".v1-row {") : css.index("}", css.index(".v1-row {"))]
    assert "user-select: none" in row and "-webkit-touch-callout: none" in row


def test_an_answer_only_phone_may_load_the_script_but_no_verb():
    assert phone_gate.answer_only_allowed("http", "GET", "/mobile-select.js")
    for path in (
        "/api/instances/end",
        "/api/instances/x/sleep",
        "/api/instances/x/pause",
        "/api/instances/x/send",
        "/api/recently-closed/1/reopen",
        "/api/instances/x/handoff",
    ):
        assert not phone_gate.answer_only_allowed("http", "POST", path), path


def test_names_go_in_as_text_only():
    sel = SEL.read_text()
    assert "innerHTML" not in sel
    assert "insertAdjacentHTML" not in sel
    assert re.search(r"\.textContent = ", sel)


def test_an_answer_only_phones_session_sheet_has_no_button():
    """Its long press still opens the session's sheet: the head and a line,
    none of the actions core/phone_gate.py refuses it."""
    mob = MOBILE.read_text()
    body = mob[mob.index("  function renderActSheet() {") :]
    gate = body.index("MW.answerOnly() !== false")
    assert gate < body.index("waitBlock(title, rm")
    assert gate < body.index("restartRow(title, inst")
    assert "This phone can only answer: act on " in body[gate : gate + 400]
    assert "return;" in body[gate : gate + 400]
