"""The plan card on the phone (mobile-stack.js, mobile-work.js; judge
finding 1): the same card as the desktop, from ``GET /api/decisions`` — the
plan on it, read as headings, lists and code, scrolling inside the card with
Show all; a plan it could not read said plainly; buttons that say what they
send. The pure parts run under node.
"""

from __future__ import annotations

import json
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
    assert 'if (c.kind === "plan" && c.plan) card.appendChild(planEl(' in src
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
