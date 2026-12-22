"""The phone page's permission cards: two buttons on every card, at once, and
a No that keeps its word ("Answers No and tells it why").

``backend/web/static/mobile.js`` is hand-written (no build), so these pin its
source: the walk at 390 px found a second permission card with one "Answer…"
button, the first card's buttons arriving only after a request of their own,
and a No that answered and moved on without ever asking why.
"""

from __future__ import annotations

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[2] / "backend/web/static/mobile.js").read_text()


def _fn(name: str) -> str:
    start = JS.index("  function %s(" % name)
    end = JS.index("\n  }\n", start)
    return JS[start:end]


def test_the_card_reads_the_prompt_the_row_already_carries():
    body = _fn("flockDialogFor")
    row = body.index("return a.dialog;")
    assert "a.dialog.parsed" in body[:row] and "String(a.dialog_id" in body[:row]
    # Before any request of its own.
    assert row < body.index("fetch(")


def test_every_permission_card_gets_its_two_buttons_not_only_the_first():
    assert 'var yn = r.needs === "asking" ? flockYesNo(flockDialogFor(inst)) : null;' in JS
    assert 'r.needs === "asking" && !compact ? flockYesNo' not in JS
    # Smaller on the cards after the first, where the effect line is the tooltip.
    assert 'row.className = "fl-yn" + (compact ? " fl-yn-sm" : "");' in JS
    assert re.search(r"el\.title = does;\s+if \(compact\) return;", JS)


def test_no_answers_and_then_asks_why_on_the_same_sheet():
    answer = _fn("askAnswer")
    assert "function askAnswer(opt, thenWhy)" in JS
    ok = answer[answer.index("if (r.ok) {") :]
    why = ok[: ok.index("askDone(e,")]
    assert "if (thenWhy) {" in why and "ask.why = e.key;" in why
    assert "ask.answered[e.key] = true;" in why  # answered at once, whatever comes next
    # Only the pair's No asks why.
    assert 'askAnswer(x[0], x[1] === "no")' in JS


def test_the_sheet_stays_on_the_session_while_the_reason_is_written():
    assert "if (e && ask.why === e.key) { askRender(); return; }" in JS
    render = _fn("askRender")
    assert 'askTextEl.placeholder = why ? "Say why"' in render
    assert 'askLaterBtn.textContent = why ? "Skip"' in render
    assert "Answered No. Why not?" in render


def test_skip_sends_nothing_and_the_reason_goes_behind_the_sheet():
    later = _fn("askLater")
    skip = later[later.index("if (ask.why === e.key) {") :]
    skip = skip[: skip.index("return;")]
    assert "fetch(" not in skip and 'ask.why = "";' in skip
    send = _fn("askSend")
    assert "if (ask.why === e.key) { askSendWhy(e, text); return; }" in send
    why = _fn("askSendWhy")
    # The sheet moves on first; the words follow, and a failure keeps them.
    assert why.index("askAdvance();") < why.index("fetch(")
    assert "dialog_safe" in _fn("askSendBody")
    assert "it was: \" + text" in why
    assert "j.in_dialog && tries++ < 3" in why


def test_closing_the_sheet_ends_the_why_step():
    close = _fn("askClose")
    assert 'ask.why = "";' in close
    entry = _fn("askSetEntry")
    assert 'ask.why = "";' in entry


def test_a_dialog_of_choices_is_a_question_on_the_phone_too():
    assert 'inst.asking.kind === "dialog" && !inst.asking.select' in JS
