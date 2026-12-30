"""The plan card on the phone (mobile-stack.js, mobile-work.js; judge
finding 1): the same card as the desktop, from ``GET /api/decisions`` — the
plan on it, read as headings, lists and code, scrolling inside the card with
Show all; a plan it could not read said plainly; buttons that say what they
send. The pure parts run under node.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import decisions as D
from backend.web.core import outbox
from backend.web.core import plan_card as P

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
STACK = STATIC / "mobile-stack.js"
WORK = STATIC / "mobile-work.js"
CSS = STATIC / "mobile.css"
NOW = 500_000.0

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def stack(expr: str):
    out = subprocess.run(
        [
            "node",
            "-e",
            "const S = require(%s);\nprocess.stdout.write(JSON.stringify((%s)));"
            % (json.dumps(str(STACK)), expr),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _plan_card() -> dict:
    body = {
        "id": "d1",
        "parsed": True,
        "kind": "dialog",
        "question": "Ready to code? Would you like to proceed?",
        "options": [
            {"key": "1", "label": "Yes, and auto-accept edits", "kind": "always"},
            {"key": "2", "label": "Yes, and manually approve edits", "kind": "yes"},
            {"key": "3", "label": "No, keep planning", "kind": "no"},
        ],
    }
    dialog = P.enrich(
        body,
        "",
        "mf",
        NOW,
        records=lambda _n: [
            {
                "ts": NOW - 40,
                "ev": "pre",
                "kind": "plan",
                "id": "t1",
                "plan": "# Rate limiter\n\n1. Add a bucket in `app/ratelimit.py`\n   - test it\n\n```py\nb = Bucket()\n```",
            }
        ],
    )
    row = {
        "title": "rate-limit-plan",
        "repo": "/src/acme-api",
        "branch": "b",
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "clarify",
        "activity_since": NOW - 30,
        "asking": {"kind": "dialog", "ts": NOW - 30, "seq": 1, "dialog": dialog},
    }
    waiting = outbox.build([row], [], {}, now=NOW, today_start=NOW)["groups"]["waiting"]
    [card] = D.build([row], waiting, now=NOW)
    return D.public(card)


def test_the_phone_gets_the_plan_card_with_words_that_say_what_they_send():
    card = _plan_card()
    f = stack("S.face(%s, false)" % json.dumps(card))
    assert f["yes"]["label"] == "Start, and ask before each edit"
    assert f["yes"]["effect"].endswith("Answers “2. Yes, and manually approve edits”")
    assert f["no"]["label"] == "Keep planning…" and f["note"] is True
    assert [x["label"] for x in f["extras"]] == [
        "Start, and edit without asking",
        "Open session",
    ]
    # A plan stays on this computer: a swipe may answer it (not outward).
    assert f["outward"] is False


def test_the_plan_reads_as_headings_lists_and_code():
    blocks = stack("S.planBlocks(%s)" % json.dumps(_plan_card()["plan"]["text"]))
    assert blocks == [
        {"kind": "h", "level": 1, "text": "Rate limiter"},
        {"kind": "gap"},
        {
            "kind": "li",
            "mark": "1.",
            "depth": 0,
            "text": "Add a bucket in `app/ratelimit.py`",
        },
        {"kind": "li", "mark": "•", "depth": 1, "text": "test it"},
        {"kind": "gap"},
        {"kind": "code", "text": "b = Bucket()"},
    ]
    assert stack("S.planSpans('Add `x` and **y**')") == [
        {"kind": "t", "text": "Add "},
        {"kind": "code", "text": "x"},
        {"kind": "t", "text": " and "},
        {"kind": "b", "text": "y"},
    ]


def test_a_plan_it_could_not_read_is_said_plainly():
    assert stack("S.planNote({found: false})") == P.MISSING
    assert stack("S.PLAN_MISSING") == P.MISSING
    assert stack("S.planNote({found: true, note: %s})" % json.dumps(P.CUT)) == P.CUT


def test_both_phone_cards_draw_the_plan_as_text_and_it_scrolls_inside_the_card():
    src = STACK.read_text()
    fn = src[src.index("  function planEl(") : src.index("  // ---- answering")]
    # Text only: never markup from the agent's words.
    assert "innerHTML" not in fn and "insertAdjacentHTML" not in fn
    assert '"Show all " + lines + " lines"' in fn
    assert '"Open the session"' in fn
    # The plan once: drawn by the card unless its answer block already shows
    # it (w138: the block carries the plan text).
    assert (
        'if (c.kind === "plan" && c.plan && !(abm && abm.what && abm.what.plan)) card.appendChild(planEl('
        in src
    )
    assert (
        'if (c.kind === "plan" && c.plan && stp && stp.planEl) card.appendChild(stp.planEl('
        in WORK.read_text()
    )
    css = CSS.read_text()
    assert (
        "html.v1 .v1s-plan-body { padding: var(--s2) var(--s3); max-height: 16em; overflow-y: auto;"
        in css
    )
    assert (
        'html.v1 .v1s-plan[data-all="true"] .v1s-plan-body { max-height: none; }' in css
    )


# --------------------------------------------------------------------------- #
# The phone's own ask sheet (mobile.js): its Yes/No pair over every recorded
# prompt says what it presses, as the desktop's does
# --------------------------------------------------------------------------- #
MOBILE = STATIC / "mobile.js"
PROMPTS = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "src"
    / "__tests__"
    / "fixtures"
    / "recordedPrompts.json"
)


def _sheet_pairs() -> dict:
    js = MOBILE.read_text()
    fns = js[
        js.index("  var ASK_PAIR_WORDS = {") : js.index("  function askErr(msg) {")
    ]
    script = (
        "var localStorage = { getItem: function () { return 'friendly'; } };\n"
        + fns
        + "\nvar all = %s, out = {};\n" % PROMPTS.read_text()
        + "Object.keys(all).forEach(function (n) { var d = all[n];"
        " if (!d.parsed || d.kind === 'select') return; var p = askYesNoPair(d);"
        " if (!p) { out[n] = null; return; } var w = askPairWords(d, p);"
        " out[n] = { yes: [w.yes, w.yesDoes, p.yes.key, p.yes.label, p.yes.kind],"
        " no: [w.no, w.noDoes, p.no.key, p.no.label, p.no.kind], quits: w.quits }; });\n"
        "process.stdout.write(JSON.stringify(out));"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def test_the_phone_sheet_pair_says_what_it_presses_on_every_recorded_prompt():
    pairs = _sheet_pairs()
    assert len(pairs) > 60
    quits = re.compile(r"\b(exit|quit)\b", re.I)
    for name, p in pairs.items():
        if p is None:
            continue
        (yl, yd, yk, ylab, ykind), (nl, nd, nk, nlab, nkind) = p["yes"], p["no"]
        lo = ylab.lower().replace("’", "'")
        if yl in ("Sure, just this once",):
            assert ykind == "yes" and "trust" not in lo, (name, ylab)
            assert not any(h in lo for h in ("auto-accept", "always", "bypass")), (
                name,
                ylab,
            )
        elif yl == "Trust this folder":
            assert ykind == "yes", name
        else:
            assert name.startswith("claude_plan"), (name, yl)
            assert (
                yl == "Start, and ask before each edit" and "manually approve" in lo
            ), name
        if nl == "Quit":
            assert quits.search(nlab) and p["quits"], name
        else:
            assert not quits.search(nlab), (name, nl, nlab)
        for words, key, label in ((yd, yk, ylab), (nd, nk, nlab)):
            m = re.search(r"Answers “(.+)”", words)
            if m:
                assert m.group(1) in (label, "%s. %s" % (key, label)), name
    # The cases that lied before: a plan, a trust gate whose No quits.
    assert pairs["claude_plan_2_1_358"]["yes"][:1] == [
        "Start, and ask before each edit"
    ]
    assert pairs["claude_plan_2_1_358"]["no"][0] == "Keep planning…"
    assert pairs["claude_trust_folder"]["yes"][0] == "Trust this folder"
    assert pairs["claude_trust_folder"]["no"][0] == "Quit"


def test_a_quitting_no_on_the_phone_sheet_is_answered_with_no_reason_box():
    js = MOBILE.read_text()
    assert '[[pair.no, "no", w.quits ? w.no : "\\u270e " + w.no, w.noDoes]' in js
    assert (
        'if (x[1] === "no" && !w.quits) askWhyStart(x[0]); else askAnswer(x[0]);' in js
    )
    assert '"Keep planning without a note"' in js


def test_the_plan_in_the_phone_answer_block_is_formatted_and_scrolls():
    """CI 623: with the plan in the answer block (w138) the phone printed its
    markdown as one line of text ("# Rate limiter 1. Add …"); it is drawn by
    planEl again: headings, a list, code, in its own scrolling box."""
    from .test_phone_stack import _body, screen

    card = _plan_card()
    assert (card.get("answer") or {}).get("what", {}).get("plan"), card.get("answer")
    got = screen(
        _body(card),
        "S.open(); await tick(); await tick();\n"
        "const plans = all(home, cls('v1s-plan'));\n"
        "const raw = all(home, cls('v1s-ab-plan'));\n"
        "done({ plans: plans.length, raw: raw.length,\n"
        "  label: plans[0] && plans[0].getAttribute('aria-label'),\n"
        "  heads: plans[0] ? all(plans[0], cls('v1s-plan-h')).map((h) => h.textContent) : [],\n"
        "  code: plans[0] ? all(plans[0], cls('v1s-plan-code')).map((c) => c.textContent) : [],\n"
        "  body: plans[0] ? all(plans[0], cls('v1s-plan-body')).length : 0 });",
    )
    assert got["plans"] == 1, got  # once: the block's, not the card's too
    assert got["raw"] == 0, got
    assert got["label"] == "The plan"
    assert got["heads"] == ["Rate limiter"]
    assert got["code"] == ["b = Bucket()"]
    assert got["body"] == 1  # the box that scrolls (mobile.css max-height 16em)
